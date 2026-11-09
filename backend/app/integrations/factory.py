"""Resolve each integration to its real or mock implementation from settings."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.config import Mode, Settings
from app.integrations.base import AlertsProvider, HotelProvider, RestaurantProvider, RoutingProvider, TransportProvider, WeatherProvider
from app.integrations.places import PlaceRegistry
from app.integrations.mock.providers import MockAlerts, MockBuses, MockFlights, MockHotels, MockRestaurants, MockRouting, MockTrains, MockWeather
from app.integrations.real.clients import NominatimRestaurants, OpenMeteoWeather, OrsRouting, VisualCrossingAlerts
from app.models.schemas import Destination

log = logging.getLogger(__name__)


@dataclass
class Integrations:
    """Bundle of resolved providers, with the mode actually in effect (for README/health reporting)."""

    weather: WeatherProvider
    alerts: AlertsProvider
    routing: RoutingProvider
    trains: TransportProvider
    buses: TransportProvider
    flights: TransportProvider
    hotels: HotelProvider
    modes: dict[str, str]
    places: PlaceRegistry
    restaurants: RestaurantProvider


def _no_real(name: str) -> None:
    log.warning("%s has no real provider (needs a licensed API); using mock", name)


def build_integrations(s: Settings, destinations: list[Destination]) -> Integrations:
    """Build providers; any real integration lacking its key degrades to mock with a warning."""
    modes: dict[str, str] = {}

    wm = s.effective_mode(s.weather_mode, "x", "weather")  # Open-Meteo needs no key
    modes["weather"] = wm.value
    weather = OpenMeteoWeather(s.open_meteo_base_url) if wm is Mode.REAL else MockWeather()

    am = s.effective_mode(s.weather_alerts_mode, s.visual_crossing_api_key, "weather_alerts")
    modes["weather_alerts"] = am.value
    alerts = VisualCrossingAlerts(s.visual_crossing_api_key) if am is Mode.REAL else MockAlerts()

    rm = s.effective_mode(s.routing_mode, s.ors_api_key, "routing")
    modes["routing"] = rm.value
    routing = OrsRouting(s.ors_base_url, s.ors_api_key) if rm is Mode.REAL else MockRouting()

    for name, mode in (("trains", s.trains_mode), ("flights", s.flights_mode), ("hotels", s.hotels_mode)):
        if mode is Mode.REAL:
            _no_real(name)
        modes[name] = "mock"
    modes["buses"] = "mock"
    rest_mode = s.effective_mode(s.restaurants_mode, "x", "restaurants")  # OSM/Nominatim needs no key
    modes["restaurants"] = rest_mode.value
    restaurants = NominatimRestaurants() if rest_mode is Mode.REAL else MockRestaurants()
    places = PlaceRegistry(destinations)
    return Integrations(weather, alerts, routing, MockTrains(places), MockBuses(places),
                        MockFlights(places), MockHotels(destinations), modes, places, restaurants)
