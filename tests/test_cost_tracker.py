import os
import sys

# Ensure src in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../src')))

from chemconsensus.telemetry.cost_tracker import CostTracker, BudgetExceededError

temp_tracker_file = "/tmp/test_tracker.json"
if os.path.exists(temp_tracker_file):
    os.remove(temp_tracker_file)

print("Starting tests...")

# Test 1
tracker = CostTracker(max_budget_usd=0.5, tracking_file=temp_tracker_file, enabled=True)
tracker.add_usage(model="gpt-4", cost_usd=0.2, input_tokens=100, output_tokens=50)
tracker.check_budget()  # Should not raise
print("Test 1 Passed")

# Test 2
tracker = CostTracker(max_budget_usd=0.5, tracking_file=temp_tracker_file, enabled=True)
tracker.add_usage(model="gpt-4", cost_usd=0.6, input_tokens=200, output_tokens=100)
try:
    tracker.check_budget()
    raise Exception("Test 2 Failed: BudgetExceededError NOT raised!")
except BudgetExceededError:
    print("Test 2 Passed: Error successfully caught")

# Test 3
if os.path.exists(temp_tracker_file):
    os.remove(temp_tracker_file)
tracker1 = CostTracker(max_budget_usd=1.0, tracking_file=temp_tracker_file, enabled=True)
tracker1.add_usage(model="gpt-4", cost_usd=0.3, input_tokens=10, output_tokens=10)
tracker2 = CostTracker(max_budget_usd=1.0, tracking_file=temp_tracker_file, enabled=True)
assert abs(tracker2.total_cost_usd - 0.3) < 0.001
print("Test 3 Passed: Persistence logic OK")

# Test 4
# tracker3 loads accumulated state from Test 3 (10 input, 10 output, $0.30)
# then adds 1000 input, 500 output, $0.30 → totals: 1,010 input, 510 output, $0.60
tracker3 = CostTracker(max_budget_usd=1.0, tracking_file=temp_tracker_file, enabled=True)
tracker3.add_usage(model="gpt-4", cost_usd=0.3, input_tokens=1000, output_tokens=500, cache_read_tokens=100, cache_creation_tokens=50, is_helper=False)
out = tracker3.format_total_cost()
assert "1,010 input" in out
assert "$0.6000" in out  # 0.3 + 0.3 from previous persistence
print("Test 4 Passed: Formatting output OK")

print("All tasks completed successfully!")
