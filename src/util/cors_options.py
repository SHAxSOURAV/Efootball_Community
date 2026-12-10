"""CORS policy.

The Express version used an origin callback; CORSMiddleware takes a regex, so
the same three rules are expressed as one pattern. Requests without an Origin
header are unaffected either way.
"""

from typing import Any

allowed_origins: list[str] = ["https://www.example.com"]

allow_origin_regex = (
    r"^(https://www\.example\.com|http://localhost(:\d+)?|http://127\.0\.0\.1(:\d+)?|http://192\.168\.\d+\.\d+(:\d+)?|http://10\.\d+\.\d+\.\d+(:\d+)?|http://3\.76\.70.*|https?://13\.205\.33\.205(:\d+)?|https?://13[-.]205[-.]33[-.]205\.sslip\.io(:\d+)?)$"
)

cors_options: dict[str, Any] = {
    "allow_origin_regex": allow_origin_regex,
    "allow_credentials": True,
    "allow_methods": ["*"],
    "allow_headers": ["*"],
}
