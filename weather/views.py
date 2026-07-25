from django.shortcuts import render
import json
import urllib.request
import urllib.parse
import urllib.error
import os
from dotenv import load_dotenv

load_dotenv()

def index(request):
    data = {}
    
    if request.method == 'POST':
        city = request.POST.get('city', '').strip()
        API_KEY = os.getenv('OPENWEATHER_API_KEY')

        if city and API_KEY:
            try:
                # Converting city name into safe version for url (example: "New York" -> "New%20York")
                safe_city = urllib.parse.quote(city)
                url = f'http://api.openweathermap.org/data/2.5/weather?q={safe_city}&appid={API_KEY}'
                
                res = urllib.request.urlopen(url).read()
                json_data = json.loads(res)

                # Converting from Kelvin to Celcius (K - 273.15)
                temp_k = json_data['main']['temp']
                temp_c = round(temp_k - 273.15, 1)

                data = {
                    "country_code": str(json_data['sys']['country']),
                    "coordinate": f"{json_data['coord']['lon']}, {json_data['coord']['lat']}",
                    "temp": temp_c,
                    "pressure": str(json_data['main']['pressure']),
                    "humidity": str(json_data['main']['humidity']),
                    "city": city.title(),
                }
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    data = {'error': 'Make sure that the city name is written without mistakes.'}
                else:
                    data = {'error': 'An error occured.'}
            except Exception:
                data = {'error': 'Try again later.'}

    return render(request, 'index.html', {'data': data})