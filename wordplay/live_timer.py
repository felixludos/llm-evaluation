import io
import queue
import threading
import time
import contextlib
import traceback
from pathlib import Path
import sys
from typing import Optional, Callable, Any, Union
import tempfile
import builtins

from rich.live import Live
from rich.console import Console


class _QueueWriter(io.TextIOBase):
	"""A file-like object that writes to a queue.Queue."""

	def __init__(self, content_queue: queue.Queue):
		super().__init__()
		self.content_queue = content_queue

	def write(self, s: str) -> int:
		self.content_queue.put(s)
		return len(s)

	def writable(self) -> bool:
		return True

	def flush(self):
		pass  # No-op


def _tail_thread(
		source: Union[io.TextIOBase, Path],
		content_queue: queue.Queue,
		stop_event: threading.Event,
		chunk_size: int = 4096
):
	"""
	Tails a given file path or IO stream and puts new content
	into the queue.

	This function is more robust:
	1. Handles file open/permission errors.
	2. Fixes a resource leak by closing the file if opened via a Path.
	3. Fixes a race condition between stop_event and file opening.
	"""
	buffer: Optional[io.TextIOBase] = None
	try:
		if isinstance(source, Path):
			# 1. Wait for the file to exist, periodically checking stop_event
			while not source.exists() and not stop_event.is_set():
				time.sleep(0.05)

			# 2. Check if we stopped while waiting
			if stop_event.is_set():
				return  # Clean exit

			# 3. Open the file (now inside the try block)
			buffer = source.open('r', encoding='utf-8')
		else:
			buffer = source  # Assume it's an open, seekable IO object

		# 4. Main tailing loop
		while not stop_event.is_set():
			chunk = buffer.read(chunk_size)
			if chunk:
				content_queue.put(chunk)
			else:
				# EOF reached, wait for more content or stop
				time.sleep(0.05)

	except Exception as e:
		# 5. Report any errors (e.g., open, read)
		content_queue.put(f"\n--- TAIL ERROR ---\n{e}\n")
		content_queue.put(traceback.format_exc())

	finally:
		# 6. Clean up: close the file *if* we opened it from a Path
		if isinstance(source, Path) and buffer:
			buffer.close()


def _console_loop(
		console: Console,
		content_queue: queue.Queue,
		stop_event: threading.Event,
		desc: str,
		desc_init: Optional[str]
):
	"""Runs the rich.status UI loop in a dedicated thread."""
	start_time = time.perf_counter()
	line_buffer = ""

	try:
		with console.status(desc_init or desc.format(seconds=0., minutes=0, elapsed=0.0), spinner="dots12") as status:
			# Loop until the stop event is set
			while True:
				# --- Update Status Timer ---
				elapsed = time.perf_counter() - start_time
				status.update(desc.format(seconds=elapsed % 60, minutes=int(elapsed // 60), elapsed=elapsed))

				while not content_queue.empty():
					try:
						line_buffer += content_queue.get_nowait()
					except queue.Empty:
						break

				lines = line_buffer.split('\n')
				line_buffer = lines[-1]  # Keep the last (partial) line
				lines_to_print = lines[:-1]  # All completed lines
				for line in lines_to_print:
					console.print(line)

				time.sleep(0.05)  # UI refresh rate

				if stop_event.is_set():
					if line_buffer:
						console.print(line_buffer, end="")
					break

	except Exception as e:
		# If the console loop itself crashes, print to stderr
		sys.stderr.write(f"\n--- CONSOLE LOOP ERROR ---\n{e}\n{traceback.format_exc()}\n")


def live_timer(
		work_fn: Callable[[], None],
		desc: str = '[bold blue]Running... {minutes:02d}:{seconds:04.1f}s[/]',
		desc_init: str = None,
		stream: Union[None, io.TextIOBase, Path] = None,
		redirect: bool = True
):
	"""
	Given a blocking work function, this will run it while displaying a live
	timer on the bottom of the console.

	- work_fn: A 0-argument function to run (e.g., use functools.partial).
	- desc: The rich.status format string (must include '{elapsed:.2f}').
	- stream: An optional source to 'tail' for content (a Path or a
			seekable io.TextIOBase object) that the work_fn writes to.
	- redirect: If True, all stdout/stderr from work_fn will be captured
			 and displayed in the console.

	Note: The console is only updated when a full new line is available.
	"""
	console = Console()
	content_queue = queue.Queue()
	stop_event = threading.Event()

	all_threads = []

	# 1. Set up the console thread
	console_thread = threading.Thread(
		target=_console_loop,
		args=(console, content_queue, stop_event, desc, desc_init),
		daemon=True  # Make daemon so it exits if main thread crashes
	)
	all_threads.append(console_thread)

	# 2. Set up the optional stream-tailing thread
	if stream is None:
		assert redirect, ("If 'stream' is None, 'redirect' must be True. "
						  "Otherwise there are no sources of content.")
	else:
		tail_thread = threading.Thread(
			target=_tail_thread,
			args=(stream, content_queue, stop_event),
			daemon=True  # Make daemon
		)
		all_threads.append(tail_thread)

	# --- Start threads ---
	for t in all_threads:
		t.start()

	# NOTE: Using contextlib.redirect_stdout/stderr does not seem to work, because rich overrides it (somehow)
	# 	So I'm using a monkey patch instead. :/
	original_print = builtins.print
	patch_writer = _QueueWriter(content_queue) if redirect else io.StringIO()
	def patched_print(*args, sep=' ', end='\n', flush=False, file=None):
		if file is None:
			file = patch_writer
		file.write(sep.join(str(a) for a in args) + end)
		if flush:
			file.flush()

	builtins.print = patched_print
	start_time = time.perf_counter()
	try:
		work_fn()

	except:
		builtins.print = original_print
		stop_event.set()
		raise

	finally:
		builtins.print = original_print
		stop_event.set()
		for t in all_threads:
			t.join(timeout=0.5)  # Add a short timeout

	finish_time = time.perf_counter()

	# --- Final Drain & Print ---
	line_buffer = ""
	while not content_queue.empty():
		try:
			line_buffer += content_queue.get_nowait()
		except queue.Empty:
			break
	if line_buffer:
		console.print(line_buffer, end="")

	console.print()  # Final newline to clear the prompt

	return finish_time - start_time

