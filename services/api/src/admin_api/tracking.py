"""Link tracking rewriter — rewrites HTML links to go through the tracking proxy.

Uses the configured server hostname for tracking URLs.
Generates per-message unsub tokens and injects List-Unsubscribe headers.
"""

import hashlib
import re
import uuid
from urllib.parse import quote, urlencode


def generate_unsub_token(list_id: str | uuid.UUID, address: str) -> str:
    """Generate a deterministic unsubscribe token for a list+address pair."""
    raw = f"{list_id}:{address.lower()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def rewrite_html_links(
    html: str,
    *,
    hostname: str,
    message_id: str | uuid.UUID,
) -> str:
    """Rewrite all <a href="..."> links in HTML to go through click tracking.

    Tracking URL format: https://{hostname}/t/c/{message_id}?url={original_url}

    Skips:
    - mailto: links
    - Unsubscribe links (already pointing to /unsubscribe/)
    - Anchor links (#)
    - javascript: links
    """
    def replace_link(match: re.Match) -> str:
        prefix = match.group(1)  # href=" or href='
        url = match.group(2)
        suffix = match.group(3)  # closing quote

        # Skip non-trackable URLs
        lower_url = url.lower().strip()
        if any(lower_url.startswith(s) for s in ("mailto:", "javascript:", "#", "/unsubscribe")):
            return match.group(0)
        if "/t/c/" in url:  # Already tracked
            return match.group(0)

        scheme = "https" if hostname != "localhost" else "http"
        tracked = f"{scheme}://{hostname}/t/c/{message_id}?url={quote(url, safe='')}"
        return f"{prefix}{tracked}{suffix}"

    # Match href="..." or href='...'
    pattern = r"""(href=["'])([^"']+)(["'])"""
    return re.sub(pattern, replace_link, html, flags=re.IGNORECASE)


def inject_open_pixel(
    html: str,
    *,
    hostname: str,
    message_id: str | uuid.UUID,
) -> str:
    """Inject a 1x1 tracking pixel before </body> in HTML."""
    scheme = "https" if hostname != "localhost" else "http"
    pixel = f'<img src="{scheme}://{hostname}/t/o/{message_id}" width="1" height="1" alt="" style="display:none" />'

    if "</body>" in html.lower():
        # Insert before </body>
        idx = html.lower().rfind("</body>")
        return html[:idx] + pixel + html[idx:]
    else:
        return html + pixel


def build_list_unsubscribe_headers(
    *,
    hostname: str,
    token: str,
    list_address: str,
) -> dict[str, str]:
    """Build RFC 2369 List-Unsubscribe and RFC 8058 List-Unsubscribe-Post headers.

    Returns headers dict to be added to the outgoing email:
    - List-Unsubscribe: <mailto:unsub+{token}@{domain}>, <https://{hostname}/unsubscribe/{token}>
    - List-Unsubscribe-Post: List-Unsubscribe=One-Click
    """
    scheme = "https" if hostname != "localhost" else "http"
    domain = list_address.rsplit("@", 1)[-1] if "@" in list_address else hostname

    mailto_unsub = f"mailto:unsub+{token}@{domain}"
    http_unsub = f"{scheme}://{hostname}/unsubscribe/{token}"

    return {
        "List-Unsubscribe": f"<{mailto_unsub}>, <{http_unsub}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
