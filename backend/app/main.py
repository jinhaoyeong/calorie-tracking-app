"""Pinggan API: dish recognition and standard-serving nutrition lookup."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.concurrency import run_in_threadpool

from .classifier import (
    MODEL_FILE,
    Classifier,
    DemoClassifier,
    Prediction,
    RecognitionError,
    load_classifier,
)
from .components import ComponentDetector, meal_nutrition, name_meal
from .config import Settings, load_settings
from .imaging import ImageRejected, decode_upload
from .nutrition import NutritionDatabase
from .vision import ClaudeClassifier

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

TOP_K = 3
DISCLAIMER = (
    "The photo is used only to identify the dish. Calories are for a referenced standard "
    "serving, not the portion in the photo. This is not medical or dietary advice."
)


def create_app(
    settings: Settings | None = None,
    classifier: Classifier | None = None,
    nutrition: NutritionDatabase | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    nutrition = nutrition or NutritionDatabase.from_file(settings.foods_path)
    classifier = classifier or select_classifier(settings, nutrition)
    components = ComponentDetector(settings.model_dir)

    app = FastAPI(title="Pinggan API", version="0.1.0")
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["*"],
        )

    @app.exception_handler(ImageRejected)
    @app.exception_handler(RecognitionError)
    async def rejected(_request, exc: ImageRejected | RecognitionError):
        return JSONResponse(
            status_code=exc.status, content={"detail": {"code": exc.code, "message": exc.message}}
        )

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "model": classifier.info.as_dict(),
            "confidence_threshold": settings.confidence_threshold,
            "nutrition_version": nutrition.version,
        }

    @app.get("/api/foods")
    def foods():
        return nutrition.as_dict()

    @app.post("/api/predict")
    async def predict(image: UploadFile = File(...)):
        # Read one byte past the limit so oversize uploads are detected without reading them fully.
        data = await image.read(settings.max_upload_bytes + 1)
        await image.close()
        picture = await run_in_threadpool(
            decode_upload,
            data,
            max_bytes=settings.max_upload_bytes,
            min_side=settings.min_image_side,
        )
        ranked, inference_ms = await run_in_threadpool(_timed_predict, classifier, picture)
        parts = await run_in_threadpool(components.detect, picture)
        named = name_meal(parts, ranked[0].food_id if ranked else None)
        if named["food_id"]:
            ranked = _prefer_named(ranked, named["food_id"])

        top = ranked[0]
        part_nutrition = meal_nutrition(parts)
        # If no parts were seen, keep the dish-model nutrition so existing scan
        # clients still get a serving. When parts were seen, calories come from those parts.
        dish_nutrition = nutrition.get(top.food_id) if (named["supported"] or not parts) else None
        return {
            "predictions": [
                {
                    "food_id": p.food_id,
                    "name": nutrition.name_for(p.food_id),
                    "confidence": round(p.confidence, 4),
                    "addons": list(p.addons),
                }
                for p in ranked[:TOP_K]
            ],
            "low_confidence": top.confidence < settings.confidence_threshold or (bool(parts) and not named["supported"]),
            "confidence_threshold": settings.confidence_threshold,
            "parts": [part.as_dict() for part in parts],
            "meal": named,
            # Part servings when parts were seen; otherwise the named dish serving.
            "nutrition": _nutrition_payload(dish_nutrition, part_nutrition),
            "part_nutrition": part_nutrition,
            "model": {
                "name": classifier.info.name,
                "architecture": classifier.info.architecture,
                "mode": classifier.info.mode,
            },
            "inference_ms": round(inference_ms, 1),
            "disclaimer": DISCLAIMER,
        }

    _mount_frontend(app, settings.frontend_dist)
    return app


def select_classifier(settings: Settings, nutrition: NutritionDatabase) -> Classifier:
    """The exported ONNX model when there is one, else Claude when a key is set, else the demo."""
    choice = settings.recognizer
    if choice == "demo":
        return DemoClassifier(nutrition.scan_ids)
    has_model = (settings.model_dir / MODEL_FILE).exists()
    if choice == "claude" or (choice == "auto" and settings.has_anthropic_key and not has_model):
        log.info("Recognising dishes with Claude (%s).", settings.claude_model)
        return ClaudeClassifier(nutrition, model=settings.claude_model)
    return load_classifier(settings.model_dir, nutrition.scan_ids)


def _prefer_named(ranked: list[Prediction], food_id: str) -> list[Prediction]:
    chosen = next((item for item in ranked if item.food_id == food_id), None)
    if chosen is None:
        chosen = Prediction(food_id, max((item.confidence for item in ranked), default=0.5))
    rest = [item for item in ranked if item.food_id != food_id]
    return [chosen, *rest]


def _nutrition_payload(dish: dict | None, parts: dict | None) -> dict | None:
    if parts is None:
        return dish
    payload = dict(dish or {})
    if dish is not None:
        payload["id"] = dish["id"]
    payload["energy_kcal"] = parts["energy_kcal"]
    payload["carbohydrate_g"] = parts["carbohydrate_g"]
    payload["protein_g"] = parts["protein_g"]
    payload["fat_g"] = parts["fat_g"]
    payload["basis"] = parts["basis"]
    payload["amount_measured"] = False
    payload["note"] = parts["note"]
    if dish is not None:
        payload["id"] = dish["id"]
        payload["name"] = dish["name"]
        payload["serving"] = dish["serving"]
    return payload


def _timed_predict(classifier: Classifier, picture: Image.Image) -> tuple[list[Prediction], float]:
    started = time.perf_counter()
    ranked = classifier.predict(picture)
    return ranked, (time.perf_counter() - started) * 1000


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built mobile web app from the same origin when it has been built."""
    index = dist / "index.html"
    if not index.exists():
        return
    dist = dist.resolve()
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()
