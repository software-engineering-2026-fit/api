from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.auth import router as auth_router
from app.routes.exercises import router as exercises_router
from app.routes.users import router as users_router
from app.routes.workouts import router as workouts_router
from app.routes.workout_sessions import router as workout_sessions_router


app = FastAPI()

app.include_router(users_router)
app.include_router(workouts_router)
app.include_router(workout_sessions_router)
app.include_router(auth_router)
app.include_router(exercises_router)


@app.get("/")
async def root():
    return {"message": "Hello World!!!hdrhdrh!"}

@app.get("/health")
def health():
    return {"status": "ok"}


application = CORSMiddleware(
    app=app,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://se-frontend.steensoft.dk",
        "http://se-frontend.steensoft.dk"
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
