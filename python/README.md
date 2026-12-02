# Python SDK

Use CPython 3.14. The `client/` project contains the generated service modules,
shared types and runtime. From the SDK root, build both distribution files with:

```sh
python3 scripts/python.py --python python3.14 --output /absolute/empty/directory
```

Install the wheel with `python3.14 -m pip install --no-index /path/to/wheel.whl`.
Use `from aionixone_client import AionixOne` to access the services. The runtime
uses the Python standard library.

See [SDK instructions](../README.md) for source ownership and registry installation.
