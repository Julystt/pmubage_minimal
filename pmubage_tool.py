"""Single-file pmuBAGE inspection. Published values are not calibrated quantities."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys

import numpy as np

CHANNELS = ("P", "Q", "V", "F")
EVENT_COUNTS = {"frequency": 4, "voltage": 20}
SIMULATION_FIELDS = (
    "topology_id", "true_switch_state", "delayed_switch_state", "fault_line_id",
    "fault_type", "fault_time", "observed_buses",
)
REPOSITORY = "https://github.com/NanpengYu/pmuBAGE"


def _indices(values, size, name):
    a = np.asarray(values)
    if a.ndim != 1 or a.size == 0 or a.dtype.kind not in "iu":
        raise ValueError(f"{name} must be a nonempty list of integers")
    if np.any(a < 0) or np.any(a >= size) or np.unique(a).size != a.size:
        raise ValueError(f"{name} must be unique and in [0, {size - 1}]")
    return a.astype(np.int64)


def _integer(value, name):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} must be an integer")
    return int(value)


@dataclass
class EventSample:
    x: np.ndarray  # (selected PMU, selected time, PQVF); source values, copied
    pmu_indices: np.ndarray
    sample_indices: np.ndarray
    metadata: dict

    def pqvf(self):
        return {name: self.x[..., i] for i, name in enumerate(CHANNELS)}


class PMUFile:
    """Read-only .npy mapping. get_event returns independent, writable copies."""

    def __init__(self, path, kind="auto"):
        self.path = Path(path).expanduser().resolve()
        if kind not in ("auto", "unknown", "frequency", "voltage"):
            raise ValueError("kind must be auto, unknown, frequency, or voltage")
        if self.path.suffix.lower() != ".npy":
            raise ValueError("Expected one .npy file, not a directory or .npz archive")
        with self.path.open("rb") as f:
            header = f.read(128)
        if header.startswith(b"version https://git-lfs.github.com/spec"):
            raise ValueError("This is a Git LFS pointer, not downloaded NumPy data")
        if not header.startswith(b"\x93NUMPY"):
            raise ValueError("Not a NumPy .npy file (possibly a GitHub HTML page)")
        self.event_kind = None
        self.kind_origin = "unknown"
        if kind == "auto" and self.path.parent.name in EVENT_COUNTS:
            self.event_kind = self.path.parent.name
            self.kind_origin = "directory_name"
        elif kind in EVENT_COUNTS:
            self.event_kind = kind
            self.kind_origin = "user_argument"
        self._data = np.load(self.path, mmap_mode="r", allow_pickle=False)
        try:
            if self._data.dtype.kind not in "fiu":
                raise ValueError("PQVF must contain real numeric values, not objects or complex data")
            if self._data.ndim != 4 or self._data.shape[1:] != (4, 100, 600):
                raise ValueError(f"Expected (events, 4, 100, 600), got {self._data.shape}")
            expected = EVENT_COUNTS.get(self.event_kind)
            if self._data.shape[0] not in (4, 20) or (expected and self._data.shape[0] != expected):
                raise ValueError(f"Unexpected event count {self._data.shape[0]} for kind={self.event_kind}")
            self.shape = self._data.shape
            self.dtype = self._data.dtype
        except Exception:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        # No exported sample shares this mapping; this also releases the Windows file lock.
        if self._data is not None:
            self._data._mmap.close()
            self._data = None

    def _open_data(self):
        if self._data is None:
            raise ValueError("PMUFile is closed")
        return self._data

    def inspect(self, event_indices=None):
        data = self._open_data()
        events = _indices([0] if event_indices is None else event_indices, self.shape[0], "event_indices")
        report = {
            "file": str(self.path), "file_size_bytes": self.path.stat().st_size,
            "shape": list(self.shape), "dtype": str(self.dtype),
            "event_kind": self.event_kind, "event_kind_origin": self.kind_origin,
            "scope": {"event_indices": events.tolist(), "pmu_count": 100,
                      "samples_per_trace": 600, "whole_file": len(events) == self.shape[0],
                      "values_scanned": int(len(events) * 4 * 100 * 600)},
            "channels": {}, "all_scanned_values_finite": True,
            "has_fault_line_ground_truth": False,
        }
        # One channel at a time: even a full voltage-file scan needs no 4D copy.
        for c, name in enumerate(CHANNELS):
            a = np.asarray(data[events, c], dtype=np.float64)
            mask = np.isfinite(a)
            finite = a[mask]
            stats = {"finite_count": int(mask.sum()), "nan_count": int(np.isnan(a).sum()),
                     "posinf_count": int(np.isposinf(a).sum()), "neginf_count": int(np.isneginf(a).sum()),
                     "negative_count": int((finite < 0).sum()), "zero_count": int((finite == 0).sum()),
                     "constant_traces": int(np.sum(mask.all(axis=-1) & np.all(a == a[..., :1], axis=-1)))}
            with np.errstate(over="ignore", invalid="ignore"):
                for key, op in (("min", np.min), ("max", np.max), ("mean", np.mean), ("std", np.std)):
                    value = float(op(finite)) if finite.size else None
                    stats[key] = value if value is not None and np.isfinite(value) else None
            stats["statistics_available"] = all(stats[key] is not None for key in ("min", "max", "mean", "std"))
            report["channels"][name] = stats
            report["all_scanned_values_finite"] &= bool(mask.all())
        report["notes"] = [
            "Only the listed events were numerically scanned; shape describes the whole file.",
            "Statistics use finite values only; std is population std (ddof=0).",
            "Constant means exactly equal across a complete finite 600-sample trace; it is not a fault label.",
            "Units and physical limits are unspecified; negative values are reported, not clipped.",
            "Event kind is a directory/user hint, not inferred from shape and not file authentication.",
            "PMU indices are not bus IDs. No topology or fault-line ground truth is supplied.",
        ]
        return report

    def get_event(self, event_index, pmu_indices=None, start=0, stop=600, sample_rate_hz=None):
        data = self._open_data()
        event_index = _integer(event_index, "event_index")
        if not 0 <= event_index < self.shape[0]:
            raise ValueError("event_index is outside this file")
        start, stop = _integer(start, "start"), _integer(stop, "stop")
        if not 0 <= start < stop <= 600:
            raise ValueError("Require 0 <= start < stop <= 600 (stop is exclusive)")
        pmus = _indices(np.arange(100) if pmu_indices is None else pmu_indices, 100, "pmu_indices")
        if sample_rate_hz is not None:
            sample_rate_hz = float(sample_rate_hz)
            if not np.isfinite(sample_rate_hz) or sample_rate_hz <= 0:
                raise ValueError("sample_rate_hz must be finite and positive")
        # Index after selecting the event so advanced indexing cannot move the PQVF axis.
        x = np.array(data[event_index][:, pmus, start:stop].transpose(1, 2, 0), copy=True)
        if not np.isfinite(x).all():
            raise ValueError("Selected sample contains NaN/Inf; inspect and resolve it explicitly before export")
        metadata = {
            "schema_version": "1.0",
            "source": {"dataset": "pmuBAGE", "repository": REPOSITORY,
                       "file": str(self.path), "file_name": self.path.name,
                       "event_index": event_index, "event_kind": self.event_kind,
                       "event_kind_origin": self.kind_origin,
                       "file_identity_verified_by_loader": False,
                       "original_shape": list(self.shape), "original_dtype": str(self.dtype)},
            "derived": {"layout": ["pmu", "time", "channel"], "channel_order": list(CHANNELS),
                        "pmu_indices": pmus.tolist(), "sample_start": start, "sample_stop": stop,
                        "sample_rate_hz": sample_rate_hz,
                        "sample_rate_origin": "user_argument" if sample_rate_hz else None,
                        "preprocessing": "selection_and_axis_transpose_only"},
            "not_provided_by_source": {"engineering_units": None, "inverse_scaling_parameters": None,
                                       "absolute_timestamps": None, "bus_mapping": None},
            "simulation_required": dict.fromkeys(SIMULATION_FIELDS),
            "has_fault_line_ground_truth": False,
        }
        return EventSample(x, pmus, np.arange(start, stop, dtype=np.int64), metadata)


def save_sample(sample, output_path):
    """Portable npz with a Unicode JSON scalar; reloading needs no pickle."""
    path = Path(output_path)
    if path.suffix.lower() != ".npz":
        raise ValueError("Sample output must end in .npz")
    if not np.isfinite(sample.x).all():
        raise ValueError("Refusing to export non-finite sample values")
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, x=sample.x, pmu_indices=sample.pmu_indices,
                        sample_indices=sample.sample_indices, channel_names=np.array(CHANNELS),
                        metadata_json=np.array(json.dumps(sample.metadata, ensure_ascii=False, allow_nan=False)))


def plot_sample(sample, output_path):
    import matplotlib
    matplotlib.use("Agg")  # Works without a desktop, including AutoDL.
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    installed = {font.name for font in font_manager.fontManager.ttflist}
    body_font = "Times New Roman" if "Times New Roman" in installed else "DejaVu Serif"
    heading_font = next((name for name in ("KaiTi", "Kaiti SC", "STKaiti") if name in installed), body_font)
    fs = sample.metadata["derived"]["sample_rate_hz"]
    time = sample.sample_indices / fs if fs else sample.sample_indices
    # Keep dense selections readable: exporting all PMUs does not plot 100 curves.
    shown = min(5, len(sample.pmu_indices))
    with plt.rc_context({"font.family": body_font, "font.size": 10}):
        fig, axes = plt.subplots(4, 1, figsize=(10, 8), sharex=True, layout="constrained")
        colors = ("#1565c0", "#e67e22", "#00897b", "#8e44ad", "#c0392b")
        for c, ax in enumerate(axes):
            for i in range(shown):
                ax.plot(time, sample.x[i, :, c], lw=1.1, color=colors[i], label=f"PMU index {sample.pmu_indices[i]}")
            ax.set_ylabel(f"{CHANNELS[c]}\npublished value")
            ax.grid(alpha=0.2)
        axes[0].legend(ncol=shown, fontsize=8, loc="best")
        axes[-1].set_xlabel(f"Relative time (s; user-supplied fs={fs:g})" if fs else "Sample index within source event")
        source = sample.metadata["source"]
        fig.suptitle(f"{source['file_name']} | event {source['event_index']} | first {shown} selected PMUs\n"
                     "Units unspecified; no fault-line labels", fontfamily=heading_font, fontsize=13)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=160)
        plt.close(fig)


def _write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="One original pmuBAGE .npy file")
    parser.add_argument("--kind", choices=("auto", "unknown", "frequency", "voltage"), default="auto")
    parser.add_argument("--event", type=int, default=0, help="Zero-based event index")
    parser.add_argument("--pmus", type=int, nargs="+", default=[0, 1, 2], help="Source PMU indices, not bus IDs")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--stop", type=int, default=600, help="Exclusive sample stop")
    parser.add_argument("--fs", type=float, help="Optional user-supplied rate; no absolute timestamps are inferred")
    parser.add_argument("--scan-all", action="store_true", help="Scan all events in this one file")
    parser.add_argument("--no-plot", action="store_true")
    parser.add_argument("--out", type=Path, default=Path("outputs/check"))
    args = parser.parse_args()
    try:
        args.out.mkdir(parents=True, exist_ok=True)
        names = ["inspection.json", "sample.npz", "sample_metadata.json"]
        if not args.no_plot:
            names.append("pqvf.png")
        if any((args.out / name).exists() for name in names):
            raise ValueError("Output files already exist; choose a new --out directory")
        with PMUFile(args.file, args.kind) as dataset:
            indices = list(range(dataset.shape[0])) if args.scan_all else [args.event]
            report = dataset.inspect(indices)
            _write_json(args.out / "inspection.json", report)
            print(f"shape={dataset.shape}, dtype={dataset.dtype}, kind={dataset.event_kind}")
            print(f"Numerically scanned events: {indices}; whole file: {report['scope']['whole_file']}")
            for channel, stats in report["channels"].items():
                print(f"{channel}: finite={stats['finite_count']}, NaN={stats['nan_count']}, "
                      f"+Inf={stats['posinf_count']}, -Inf={stats['neginf_count']}, "
                      f"min={stats['min']}, max={stats['max']}, constant_traces={stats['constant_traces']}")
            if not report["all_scanned_values_finite"]:
                raise ValueError("Non-finite values found in scanned events; inspection.json saved, sample not exported")
            sample = dataset.get_event(args.event, args.pmus, args.start, args.stop, args.fs)
        save_sample(sample, args.out / "sample.npz")
        _write_json(args.out / "sample_metadata.json", sample.metadata)
        if not args.no_plot:
            plot_sample(sample, args.out / "pqvf.png")
        print(f"Exported x shape={sample.x.shape}; fault_line_id=None; output={args.out.resolve()}")
        return 0
    except (OSError, ValueError, EOFError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
