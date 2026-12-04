import ssl
import time
from threading import Lock
import requests, urllib3
from requests.adapters import HTTPAdapter, Retry

ctx = ssl.create_default_context()
timeout = urllib3.util.Timeout(connect=3.05, read=6.05)
retry = urllib3.util.Retry(total=None, status=1, status_forcelist=(429, 502, 503, 504), backoff_factor=1)
http = urllib3.PoolManager(maxsize=10, ssl_context=ctx, retries=retry, timeout=timeout)
http.headers.update(urllib3.util.make_headers(keep_alive=True, accept_encoding=True))

class TimeoutSession(requests.Session):
	CUSTOM_ERRORS = requests.exceptions.ConnectionError, requests.exceptions.Timeout
	def __init__(self, timeout=None):
		requests.Session.__init__(self)
		self.timeout = timeout or (3.05, 6.05)

	def request(self, *args, **kwargs):
		kwargs.setdefault('timeout', self.timeout)
		return requests.Session.request(self, *args, **kwargs)

session = TimeoutSession()

class TokenBucket:
	def __init__(self, rate, capacity):
		self.rate = float(rate)
		self.capacity = float(capacity)
		self.tokens = float(capacity)
		self._last = time.monotonic()
		self._lock = Lock()

	def acquire(self):
		if not self.rate: return
		while True:
			with self._lock:
				now = time.monotonic()
				self.tokens = min(self.capacity, self.tokens + (now - self._last) * self.rate)
				self._last = now
				if self.tokens >= 1.0:
					self.tokens -= 1.0
					return
				wait = (1.0 - self.tokens) / self.rate
			time.sleep(wait)

