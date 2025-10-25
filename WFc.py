from flask import Flask, render_template, request, jsonify
import requests
from datetime import datetime
import json

app = Flask(__name__)

# Open-Meteo API (free, no API key required)
GEOCODING_API = "https://geocoding-api.open-meteo.com/v1/search"
WEATHER_API = "https://api.open-meteo.com/v1/forecast"

def get_coordinates(city):
    """Get latitude and longitude from city name"""
    try:
        params = {
            "name": city,
            "count": 1,
            "language": "en",
            "format": "json"
        }
        response = requests.get(GEOCODING_API, params=params)
        data = response.json()
        
        if data.get("results"):
            result = data["results"][0]
            return {
                "lat": result["latitude"],
                "lon": result["longitude"],
                "name": result["name"],
                "country": result.get("country", "")
            }
        return None
    except Exception as e:
        print(f"Error getting coordinates: {e}")
        return None

def get_weather(lat, lon):
    """Get weather data from Open-Meteo API"""
    try:
        # Open-Meteo expects `current_weather=true` and supports `daily` and `hourly` params.
        # Request hourly relative humidity so we can map humidity to the current time.
        params = {
            "latitude": lat,
            "longitude": lon,
            "current_weather": True,
            "daily": "weathercode,temperature_2m_max,temperature_2m_min,precipitation_sum",
            "hourly": "relativehumidity_2m",
            "timezone": "auto",
            "forecast_days": 7
        }
        response = requests.get(WEATHER_API, params=params, timeout=10)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"Error getting weather: {e}")
        return None

def get_weather_description(code):
    """Convert WMO weather code to description"""
    weather_codes = {
        0: "Clear sky",
        1: "Mainly clear",
        2: "Partly cloudy",
        3: "Overcast",
        45: "Foggy",
        48: "Foggy",
        51: "Light drizzle",
        53: "Moderate drizzle",
        55: "Dense drizzle",
        61: "Slight rain",
        63: "Moderate rain",
        65: "Heavy rain",
        71: "Slight snow",
        73: "Moderate snow",
        75: "Heavy snow",
        77: "Snow grains",
        80: "Slight rain showers",
        81: "Moderate rain showers",
        82: "Violent rain showers",
        85: "Slight snow showers",
        86: "Heavy snow showers",
        95: "Thunderstorm",
        96: "Thunderstorm with hail",
        99: "Thunderstorm with hail"
    }
    return weather_codes.get(code, "Unknown")

def get_weather_icon(code):
    """Get emoji icon for weather code"""
    if code == 0:
        return "☀️"
    elif code in [1, 2]:
        return "⛅"
    elif code == 3:
        return "☁️"
    elif code in [45, 48]:
        return "🌫️"
    elif code in [51, 53, 55, 61, 63, 65, 80, 81, 82]:
        return "🌧️"
    elif code in [71, 73, 75, 77, 85, 86]:
        return "❄️"
    elif code in [95, 96, 99]:
        return "⛈️"
    return "🌤️"

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/weather", methods=["POST"])
def get_weather_data():
    data = request.json
    if not data:
        data = {}
    city = data.get("city", "New York")
    
    # Get coordinates
    coords = get_coordinates(city)
    if not coords:
        return jsonify({"error": "City not found"}), 404
    
    # Get weather
    weather_data = get_weather(coords["lat"], coords["lon"])
    if not weather_data:
        return jsonify({"error": "Could not fetch weather data"}), 500
    
    # Format response
    # Open-Meteo returns `current_weather`, `daily`, and `hourly` (if requested)
    current = weather_data.get("current_weather")
    daily = weather_data.get("daily")
    hourly = weather_data.get("hourly")

    # Basic response skeleton
    response = {
        "location": f"{coords['name']}, {coords['country']}",
        "current": {},
        "forecast": []
    }

    # Fill current weather safely
    if current:
        # temperature and windspeed keys from current_weather
        temp = current.get("temperature")
        weather_code = current.get("weathercode")
        windspeed = current.get("windspeed")

        # Find humidity for the current time from hourly (if present)
        humidity = None
        if hourly and "time" in hourly and "relativehumidity_2m" in hourly:
            try:
                # current time string like '2025-10-25T12:00'
                current_time = current.get("time")
                if current_time in hourly["time"]:
                    idx = hourly["time"].index(current_time)
                    humidity = hourly["relativehumidity_2m"][idx]
            except Exception:
                humidity = None

        response["current"] = {
            "temperature": round(temp) if temp is not None else None,
            "description": get_weather_description(weather_code) if weather_code is not None else "Unknown",
            "icon": get_weather_icon(weather_code) if weather_code is not None else "🌤️",
            "humidity": humidity,
            "wind_speed": round(windspeed) if windspeed is not None else None
        }
    else:
        return jsonify({"error": "current_weather data missing from API response"}), 500
    
    # Build 7-day forecast
    # Build forecast; be defensive about lengths
    if daily:
        times = daily.get("time", [])
        max_temps = daily.get("temperature_2m_max", [])
        min_temps = daily.get("temperature_2m_min", [])
        weather_codes = daily.get("weathercode", [])
        precips = daily.get("precipitation_sum", [])

        days = min(7, len(times))
        for i in range(days):
            try:
                date = datetime.fromisoformat(times[i])
                wc = weather_codes[i] if i < len(weather_codes) else None
                response["forecast"].append({
                    "date": date.strftime("%a, %b %d"),
                    "day": date.strftime("%A"),
                    "max_temp": round(max_temps[i]) if i < len(max_temps) and max_temps[i] is not None else None,
                    "min_temp": round(min_temps[i]) if i < len(min_temps) and min_temps[i] is not None else None,
                    "description": get_weather_description(wc) if wc is not None else "Unknown",
                    "icon": get_weather_icon(wc) if wc is not None else "🌤️",
                    "precipitation": round(precips[i], 1) if i < len(precips) and precips[i] is not None else None
                })
            except Exception:
                # Skip malformed day entry
                continue
    else:
        # No daily data
        response["forecast"] = []
    
    return jsonify(response)

if __name__ == "__main__":
    # Run the app in non-debug mode to avoid the development-server warning message.
    # Keep use_reloader=False to avoid the auto-restart logs when running interactively.
    # Note: For production, run under a WSGI server such as gunicorn or waitress.
    app.run(debug=False, use_reloader=False)