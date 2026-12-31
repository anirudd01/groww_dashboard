"""The HTML/CSS/JS version of pulse_dashboard.py.

``pulse_dashboard.html`` (repo root) is the page; ``web/css`` and ``web/js`` hold its styles and
scripts; ``web/server.py`` is the small data server behind it. The Python in ``web/pages`` is a
port of each Streamlit page onto ``web/builder.py``: it calls the same ``market`` and ``ui``
functions and describes the result as JSON blocks, which the browser draws.

    python -m web.server            # then open http://127.0.0.1:8600
"""
