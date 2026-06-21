import httpx
import os

LAT = os.getenv("OPEN_METEO_LAT", "40.7128")
LON = os.getenv("OPEN_METEO_LON", "-74.0060")
LOCATION = os.getenv("OPEN_METEO_LOCATION", "New York")

WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Foggy", 48: "Icy fog", 51: "Light drizzle", 53: "Moderate drizzle",
    55: "Dense drizzle", 61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
    80: "Slight showers", 81: "Moderate showers", 82: "Violent showers",
    95: "Thunderstorm", 99: "Thunderstorm with hail",
}


async def get_weather() -> str:
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": LAT,
                    "longitude": LON,
                    "current": "temperature_2m,weather_code,wind_speed_10m",
                    "temperature_unit": "fahrenheit",
                    "windspeed_unit": "mph",
                },
            )
            data = r.json()["current"]
            temp = data["temperature_2m"]
            code = data.get("weather_code") or data.get("weathercode", 0)
            wind = data.get("wind_speed_10m") or data.get("windspeed_10m", 0)
            condition = WMO_CODES.get(code, "Unknown")
            return f"{condition}, {temp}°F, wind {wind} mph in {LOCATION}"
    except Exception as e:
        return f"Weather unavailable ({e})"
