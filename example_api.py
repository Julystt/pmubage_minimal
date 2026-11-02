"""Run from the project folder after downloading frequency_0.npy."""
import json

import numpy as np

from pmubage_tool import PMUFile, save_sample


with PMUFile("data/frequency/frequency_0.npy") as dataset:
    report = dataset.inspect([0])
    sample = dataset.get_event(0, pmu_indices=[0, 2], start=100, stop=400)

print("x:", sample.x.shape)  # (2, 300, 4), ordered as PMU/time/PQVF
print("P:", sample.pqvf()["P"].shape)  # (2, 300)
assert sample.metadata["simulation_required"]["fault_line_id"] is None
assert sample.metadata["simulation_required"]["observed_buses"] is None
save_sample(sample, "outputs/api_sample.npz")

with np.load("outputs/api_sample.npz", allow_pickle=False) as saved:
    np.testing.assert_array_equal(saved["x"], sample.x)
    metadata = json.loads(saved["metadata_json"].item())
    print("Has fault-line ground truth:", metadata["has_fault_line_ground_truth"])
print("Round-trip values verified; no physical topology or fault labels were created.")
