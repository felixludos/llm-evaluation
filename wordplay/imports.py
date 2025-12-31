# Shared imports
from typing import Any, Tuple, ContextManager, Generator, Callable, TypeVar, Sequence, Type, Union, Dict, List, Optional, Iterator, Iterable
try:
	from typing import Self
except ImportError:
	from typing_extensions import Self
from pathlib import Path
from omnibelt import JSONOBJ, JSONDATA, JSONABLE
from omnibelt import where_am_i, colorize, unspecified_argument
import random
import json
import html
import yaml
import requests
import time
from os import urandom
import traceback
import re
from collections import Counter
import textwrap
from datetime import datetime, timezone
from dateutil import tz
import tqdm
from tabulate import tabulate
import omnifig as fig