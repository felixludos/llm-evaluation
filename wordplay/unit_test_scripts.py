from .imports import *
from .live_timer import live_timer


@fig.script('_test_live_timer')
def run_test(cfg: fig.Configuration):

	def work_fn():
		for i in range(20):
			print(f"Working step {i+1}/20")
			time.sleep(0.2)

	duration = live_timer(work_fn)

	print(f"Work completed in {duration:.2f} seconds.")
