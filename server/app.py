"""Web API and demo page. Without --gpu it replays Patram's saved reads; with --gpu it also reads uploads."""
import argparse
import io
import os

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from patram_trust.images import prepare
from server.service import ROOT, TrustService

MAX_BYTES = 15_000_000


def create_app(service):
    app = FastAPI(title="Patram Trust")

    @app.get("/api/info")
    def info():
        return {"threshold": service.threshold, "uploads": service.reader is not None, "samples": service.samples()}

    @app.get("/api/samples/{sample_id}")
    def sample(sample_id: str, threshold: float):
        try:
            return service.sample(sample_id, threshold)
        except KeyError:
            raise HTTPException(404, "Unknown sample")

    @app.get("/api/samples/{sample_id}/image")
    def image(sample_id: str):
        try:
            picture = service.image(sample_id)
        except KeyError:
            raise HTTPException(404, "Unknown sample")
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=88)
        return Response(out.getvalue(), media_type="image/jpeg")

    @app.get("/api/tradeoff")
    def tradeoff(threshold: float):
        return service.tradeoff(threshold)

    @app.get("/api/results")
    def results():
        return service.results()

    @app.post("/api/check")
    def check(values: dict):
        return service.check(values)

    @app.post("/api/read")
    async def read(request: Request, threshold: float):
        if service.reader is None:
            raise HTTPException(503, "Uploads need the GPU server. Start it with --gpu.")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BYTES:
                raise HTTPException(413, "Image is larger than 15 MB")
        try:
            original = Image.open(io.BytesIO(body))
            small = max(original.size) < 800
            picture = prepare(original)
        except (UnidentifiedImageError, OSError):
            raise HTTPException(400, "This file isn't a readable image. Use JPG or PNG.")
        result = await run_in_threadpool(service.read, picture, threshold)
        if small:
            result["warning"] = "This image is very small, so a clearer photo may help. " + (result["warning"] or "")
        return result

    app.mount("/", StaticFiles(directory=os.path.join(ROOT, "server", "static"), html=True))
    return app


if __name__ == "__main__":
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--gpu", action="store_true", help="load Patram so new images can be read")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    reader = None
    if a.gpu:
        from patram_trust.patram import PatramReader
        reader = PatramReader()
    uvicorn.run(create_app(TrustService(a.results, reader)), host="127.0.0.1", port=a.port, log_level="warning")
