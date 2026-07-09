"""The Jinja2 environment. Auto-escaping is ON — plain scalars (jql, gsearch_val,
jira_url) are escaped automatically; pre-built HTML fragments are inserted with
the `|safe` filter in the template."""
from fastapi.templating import Jinja2Templates
from .config import TEMPLATES_ROOT

templates = Jinja2Templates(directory=TEMPLATES_ROOT)
