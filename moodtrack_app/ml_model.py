import joblib
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "second_sentiment_model.pkl")

model = joblib.load(MODEL_PATH)

def predict_sentiment(text):
    label = str(model.predict([text])[0])
    return "sad" if label == "sadness" else label
