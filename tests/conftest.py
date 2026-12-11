import os
import tempfile

os.environ["DEMO_MODE"] = "1"
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ["DATABASE_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
