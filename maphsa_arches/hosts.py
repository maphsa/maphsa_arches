import re
from django_hosts import patterns, host

host_patterns = patterns(
    "",
    host(re.sub(r"_", r"-", r"maphsa_arches"), "maphsa_arches.urls", name="maphsa_arches"),
)
