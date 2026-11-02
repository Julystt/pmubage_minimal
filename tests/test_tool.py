"""Offline unit tests. Generated arrays are software fixtures, not PMU simulations.

Run from the project directory: python -m unittest discover -s tests -v
The fixtures have the required array dimensions but NO physical meaning or labels.
"""

import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from pmubage_tool import PMUFile, save_sample


class PMUToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write_fixture(self, data=None, relative="frequency/frequency_0.npy"):
        """Create a test-only array; its numbers do not represent physical data."""
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if data is None:
            data = np.zeros((4, 4, 100, 600), dtype=np.float64)
        np.save(path, data)
        return path

    def test_pqvf_axis_selection_and_original_values(self):
        # Integer-coded values make axis swaps detectable; they are not measurements.
        data = np.arange(4 * 4 * 100 * 600, dtype=np.float64).reshape(4, 4, 100, 600)
        path = self.write_fixture(data)
        with PMUFile(path) as ds:
            self.assertEqual(ds.shape, (4, 4, 100, 600))
            self.assertEqual(ds.dtype, data.dtype)
            sample = ds.get_event(2, pmu_indices=[4, 1], start=12, stop=16)
            expected = np.stack([data[2, :, p, 12:16].T for p in [4, 1]])
            np.testing.assert_array_equal(sample.x, expected)
            self.assertEqual(sample.x.shape, (2, 4, 4))
            np.testing.assert_array_equal(sample.pmu_indices, [4, 1])
            np.testing.assert_array_equal(sample.sample_indices, [12, 13, 14, 15])
            self.assertEqual(sample.metadata["source"]["event_index"], 2)
            for channel, name in enumerate("PQVF"):
                np.testing.assert_array_equal(sample.pqvf()[name], expected[:, :, channel])
            # Returned values must be independent of the read-only source mapping.
            sample.x[0, 0, 0] = -999
            again = ds.get_event(2, pmu_indices=[4], start=12, stop=13)
            self.assertEqual(again.x[0, 0, 0], data[2, 0, 4, 12])
        # A returned sample remains usable after the mapped source is closed.
        self.assertEqual(sample.x[1, 0, 0], data[2, 0, 1, 12])

    def test_fault_location_fields_are_unavailable(self):
        with PMUFile(self.write_fixture()) as ds:
            sample = ds.get_event(0, pmu_indices=[0, 2])
        required = {
            "topology_id", "true_switch_state", "delayed_switch_state",
            "fault_line_id", "fault_type", "fault_time", "observed_buses",
        }
        missing = sample.metadata["simulation_required"]
        self.assertTrue(required.issubset(missing))
        self.assertTrue(all(value is None for value in missing.values()))
        self.assertEqual(sample.metadata["source"]["event_kind"], "frequency")
        self.assertEqual(sample.metadata["source"]["event_kind_origin"], "directory_name")
        self.assertIsNone(missing["observed_buses"])

    def test_shape_does_not_create_an_event_category(self):
        path = self.write_fixture(relative="unclassified/renamed.npy")
        with PMUFile(path) as ds:
            source = ds.get_event(0, pmu_indices=[0]).metadata["source"]
            self.assertIsNone(source["event_kind"])
            self.assertEqual(source["event_kind_origin"], "unknown")
        with PMUFile(path, kind="frequency") as ds:
            source = ds.get_event(0, pmu_indices=[0]).metadata["source"]
            self.assertEqual(source["event_kind"], "frequency")
            self.assertEqual(source["event_kind_origin"], "user_argument")

    def test_voltage_contract_and_explicit_category_mismatch(self):
        path = self.write_fixture(np.zeros((20, 4, 100, 600), dtype=np.float32),
                                  "voltage/voltage_0.npy")
        with PMUFile(path) as ds:
            self.assertEqual(ds.shape, (20, 4, 100, 600))
            self.assertEqual(ds.get_event(19, pmu_indices=[0]).x.dtype, np.float32)
        with self.assertRaises(ValueError):
            with PMUFile(path, kind="frequency"):
                pass

    def test_nonfinite_report_and_selected_event_rejection(self):
        data = np.zeros((4, 4, 100, 600), dtype=np.float64)
        data[0, 0, 0, 0] = np.nan
        data[0, 0, 1, 0] = np.inf
        data[0, 0, 2, 0] = -np.inf
        with PMUFile(self.write_fixture(data)) as ds:
            report = ds.inspect(event_indices=[0])
            p = report["channels"]["P"]
            self.assertEqual(p["nan_count"], 1)
            self.assertEqual(p["posinf_count"], 1)
            self.assertEqual(p["neginf_count"], 1)
            self.assertEqual(p["finite_count"], 60000 - 3)
            self.assertEqual(p["min"], 0)
            self.assertEqual(p["max"], 0)
            self.assertEqual(p["mean"], 0)
            self.assertEqual(p["std"], 0)
            self.assertEqual(report["scope"]["event_indices"], [0])
            self.assertFalse(report["scope"]["whole_file"])
            with self.assertRaises(ValueError):
                ds.get_event(0, pmu_indices=[0])
            # Invalid data elsewhere does not contaminate a finite selected sample.
            self.assertTrue(np.isfinite(ds.get_event(0, pmu_indices=[3]).x).all())
            self.assertTrue(ds.inspect(event_indices=[0, 1, 2, 3])["scope"]["whole_file"])

    def test_all_invalid_channel_has_no_invented_statistics(self):
        data = np.zeros((4, 4, 100, 600), dtype=np.float64)
        data[0, 2] = np.nan
        with PMUFile(self.write_fixture(data)) as ds:
            report = ds.inspect(event_indices=[0])
        v = report["channels"]["V"]
        self.assertEqual(v["finite_count"], 0)
        self.assertEqual(v["nan_count"], 60000)
        for name in ["min", "max", "mean", "std"]:
            self.assertIsNone(v[name])
        json.dumps(report, allow_nan=False)

    def test_constant_and_negative_values_are_not_silently_modified(self):
        data = np.zeros((4, 4, 100, 600), dtype=np.float64)
        data[0, 0] = -2
        data[0, 2] = -0.1
        with PMUFile(self.write_fixture(data)) as ds:
            report = ds.inspect(event_indices=[0])
            self.assertEqual(report["channels"]["P"]["constant_traces"], 100)
            self.assertEqual(report["channels"]["P"]["min"], -2)
            sample = ds.get_event(0, pmu_indices=[0])
        np.testing.assert_array_equal(sample.x[0, :, 0], np.full(600, -2.0))
        np.testing.assert_array_equal(sample.x[0, :, 2], np.full(600, -0.1))

    def test_invalid_selections_are_rejected(self):
        with PMUFile(self.write_fixture()) as ds:
            for event in [-1, 4]:
                with self.subTest(event=event), self.assertRaises((ValueError, IndexError)):
                    ds.get_event(event)
            for indices in [[], [-1], [100], [0, 0]]:
                with self.subTest(pmu_indices=indices), self.assertRaises((ValueError, IndexError)):
                    ds.get_event(0, pmu_indices=indices)
            for start, stop in [(-1, 20), (0, 601), (20, 20), (21, 20)]:
                with self.subTest(window=(start, stop)), self.assertRaises((ValueError, IndexError)):
                    ds.get_event(0, pmu_indices=[0], start=start, stop=stop)
            for rate in [0, -30, np.inf, np.nan]:
                with self.subTest(sample_rate_hz=rate), self.assertRaises(ValueError):
                    ds.get_event(0, pmu_indices=[0], sample_rate_hz=rate)

    def test_wrong_shapes_and_dtypes_are_rejected(self):
        cases = [
            np.zeros((4, 100, 600)),
            np.zeros((4, 3, 100, 600)),
            np.zeros((4, 4, 99, 600)),
            np.zeros((4, 4, 100, 599)),
            np.zeros((3, 4, 100, 600)),
            np.zeros((4, 4, 100, 600), dtype=np.complex64),
            np.array([{"unsafe_object": "test only"}], dtype=object),
        ]
        for i, data in enumerate(cases):
            path = self.write_fixture(data, f"invalid_{i}.npy")
            with self.subTest(shape=data.shape, dtype=data.dtype), self.assertRaises(ValueError):
                with PMUFile(path):
                    pass

    def test_html_and_git_lfs_pointer_are_not_numpy_data(self):
        for i, contents in enumerate([
            b"<!DOCTYPE html><html>Download page, not a NumPy array</html>",
            b"version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 123\n",
        ]):
            path = self.root / f"not_an_array_{i}.npy"
            path.write_bytes(contents)
            with self.subTest(i=i), self.assertRaises(ValueError):
                with PMUFile(path):
                    pass

    def test_export_round_trip_requires_no_pickle(self):
        with PMUFile(self.write_fixture()) as ds:
            sample = ds.get_event(1, pmu_indices=[3, 1], start=10, stop=20,
                                  sample_rate_hz=30)
        output = self.root / "selected.npz"
        save_sample(sample, output)
        with np.load(output, allow_pickle=False) as loaded:
            np.testing.assert_array_equal(loaded["x"], sample.x)
            np.testing.assert_array_equal(loaded["pmu_indices"], [3, 1])
            np.testing.assert_array_equal(loaded["sample_indices"], np.arange(10, 20))
            self.assertEqual(loaded["channel_names"].tolist(), list("PQVF"))
            metadata = json.loads(str(loaded["metadata_json"].item()))
            self.assertEqual(metadata, sample.metadata)
            self.assertIsNone(metadata["simulation_required"]["fault_line_id"])
            self.assertNotIn("y", loaded.files)
            self.assertNotIn("edge_index", loaded.files)


if __name__ == "__main__":
    unittest.main()
