"""AWS Lambda ASGI entrypoint for FastAPI (Mangum + Lambda Function URL)."""

from mangum import Mangum

from app.main import app

handler = Mangum(app, lifespan="off")
