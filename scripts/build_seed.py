"""Build data/seed/destinations.json and data/fixtures/transport_hubs.json from the curated tables below.

Only coarse, widely known facts are stored (coordinates to ~2 decimals, altitude, broad season windows).
Opening hours, entry fees and permit rules are left null / flagged ``needs_verification`` with an
official-source placeholder URL, per project rule 3. Run: python scripts/build_seed.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALL = list(range(1, 13))


def months(a: int, b: int) -> list[int]:
    """Inclusive month range that may wrap the year end."""
    return list(range(a, b + 1)) if a <= b else list(range(a, 13)) + list(range(1, b + 1))


# id, name, state, region, lat, lon, alt_m, hill_roads, categories, best_months, closed_months,
# road_closed_months, price_tier, tagline, aliases, permit_name|None, rail, air
D = [
    # ---- Gujarat
    ("ahmedabad", "Ahmedabad", "Gujarat", "gujarat", 23.02, 72.57, 50, False, ["heritage", "food", "culture"], months(10, 3), [], [], "mid", "Walled city, Sabarmati Ashram and Gujarati street food.", ["amdavad"], None, "Ahmedabad Jn", "Ahmedabad"),
    ("bhuj", "Bhuj", "Gujarat", "gujarat", 23.25, 69.67, 110, False, ["heritage", "craft", "culture"], months(10, 3), [], [], "budget", "Kutch gateway known for palaces and handicraft villages.", ["kutch"], None, "Bhuj", "Bhuj"),
    ("dhordo", "Dhordo and White Rann", "Gujarat", "gujarat", 23.84, 69.68, 15, False, ["nature", "culture"], months(11, 2), months(6, 9), [], "mid", "Salt desert of the Great Rann of Kutch.", ["rann of kutch", "white rann", "rann utsav"], "Rann entry permit", None, "Bhuj"),
    ("dwarka", "Dwarka", "Gujarat", "gujarat", 22.24, 68.97, 10, False, ["spiritual", "heritage"], months(10, 3), [], [], "budget", "Coastal pilgrimage town on the Saurashtra shore.", [], None, "Dwarka", "Jamnagar"),
    ("somnath", "Somnath", "Gujarat", "gujarat", 20.89, 70.40, 5, False, ["spiritual", "heritage"], months(10, 3), [], [], "budget", "Shore temple town, one of the Jyotirlinga sites.", [], None, "Veraval", "Diu"),
    ("gir", "Gir National Park (Sasan Gir)", "Gujarat", "gujarat", 21.12, 70.80, 100, False, ["wildlife", "nature"], months(12, 3), months(6, 9), [], "mid", "Forest reserve famous for the Asiatic lion.", ["sasan gir", "gir forest"], "Safari booking", "Junagadh Jn", "Diu"),
    ("vadodara", "Vadodara", "Gujarat", "gujarat", 22.31, 73.18, 40, False, ["heritage", "culture"], months(10, 3), [], [], "mid", "Palace city with Maratha-era and Gaekwad heritage.", ["baroda"], None, "Vadodara Jn", "Vadodara"),
    ("kevadia", "Statue of Unity, Kevadia", "Gujarat", "gujarat", 21.84, 73.72, 100, False, ["heritage", "family"], months(10, 3), [], [], "mid", "Monument and riverside attractions near Narmada.", ["statue of unity", "ekta nagar"], None, "Ekta Nagar", "Vadodara"),
    ("saputara", "Saputara", "Gujarat", "gujarat", 20.58, 73.75, 900, True, ["nature", "family"], months(7, 2), [], [], "budget", "Small hill station in the Sahyadri range.", [], None, None, "Surat"),
    ("junagadh", "Junagadh", "Gujarat", "gujarat", 21.52, 70.46, 107, False, ["heritage", "spiritual"], months(10, 3), [], [], "budget", "Fort town below Mount Girnar.", ["girnar"], None, "Junagadh Jn", "Diu"),
    # ---- Rajasthan
    ("jaipur", "Jaipur", "Rajasthan", "rajasthan", 26.91, 75.79, 430, False, ["heritage", "food", "shopping"], months(10, 3), [], [], "mid", "Pink City of forts, palaces and bazaars.", ["pink city"], None, "Jaipur Jn", "Jaipur"),
    ("jodhpur", "Jodhpur", "Rajasthan", "rajasthan", 26.24, 73.02, 230, False, ["heritage", "culture"], months(10, 3), [], [], "mid", "Blue City beneath Mehrangarh Fort.", ["blue city"], None, "Jodhpur Jn", "Jodhpur"),
    ("udaipur", "Udaipur", "Rajasthan", "rajasthan", 24.58, 73.68, 600, False, ["heritage", "romantic", "lakes"], months(9, 3), [], [], "premium", "City of Lakes with palace complexes.", ["lake city"], None, "Udaipur City", "Udaipur"),
    ("jaisalmer", "Jaisalmer", "Rajasthan", "rajasthan", 26.92, 70.91, 225, False, ["heritage", "desert", "culture"], months(10, 3), [], [], "mid", "Golden fort city at the edge of the Thar.", ["golden city"], None, "Jaisalmer", "Jaisalmer"),
    ("bikaner", "Bikaner", "Rajasthan", "rajasthan", 28.02, 73.31, 230, False, ["heritage", "food"], months(10, 3), [], [], "budget", "Desert city known for Junagarh Fort and bhujia.", [], None, "Bikaner Jn", "Jodhpur"),
    ("pushkar", "Pushkar", "Rajasthan", "rajasthan", 26.49, 74.55, 510, False, ["spiritual", "culture"], months(10, 3), [], [], "budget", "Sacred lake town with a famed camel fair.", [], None, "Ajmer Jn", "Jaipur"),
    ("mount_abu", "Mount Abu", "Rajasthan", "rajasthan", 24.59, 72.71, 1220, True, ["nature", "spiritual"], months(9, 3), [], [], "mid", "Rajasthan's only hill station.", [], None, "Abu Road", "Udaipur"),
    ("ranthambore", "Ranthambore", "Rajasthan", "rajasthan", 26.02, 76.50, 250, False, ["wildlife", "heritage"], months(10, 4), months(7, 9), [], "mid", "Tiger reserve around a hill fort.", ["ranthambhore"], "Safari booking", "Sawai Madhopur", "Jaipur"),
    ("chittorgarh", "Chittorgarh", "Rajasthan", "rajasthan", 24.88, 74.63, 400, False, ["heritage"], months(10, 3), [], [], "budget", "Massive hill fort of Mewar.", ["chittor"], None, "Chittaurgarh Jn", "Udaipur"),
    ("bundi", "Bundi", "Rajasthan", "rajasthan", 25.44, 75.64, 270, False, ["heritage", "culture"], months(10, 3), [], [], "budget", "Quiet town of stepwells and a painted palace.", [], None, "Bundi", "Jaipur"),
    # ---- Himachal / Ladakh
    ("shimla", "Shimla", "Himachal Pradesh", "himachal_ladakh", 31.10, 77.17, 2200, True, ["hills", "heritage", "family"], months(3, 6) + [10, 11, 12], [], [], "mid", "Colonial-era summer capital of British India.", [], None, "Shimla", "Shimla"),
    ("manali", "Manali", "Himachal Pradesh", "himachal_ladakh", 32.24, 77.19, 2050, True, ["adventure", "hills", "nature"], months(3, 6) + [10], [], [], "mid", "Beas valley base for treks and snow trips.", [], None, None, "Kullu-Manali"),
    ("dharamshala", "Dharamshala and McLeod Ganj", "Himachal Pradesh", "himachal_ladakh", 32.22, 76.32, 1450, True, ["culture", "spiritual", "hills"], months(3, 6) + [9, 10], [], [], "mid", "Tibetan culture and Dhauladhar views.", ["mcleod ganj", "mcleodganj"], None, "Pathankot", "Gaggal"),
    ("kasol", "Kasol", "Himachal Pradesh", "himachal_ladakh", 32.01, 77.31, 1640, True, ["nature", "adventure"], months(3, 6) + [9, 10], [], [], "budget", "Parvati valley riverside village.", ["parvati valley"], None, None, "Bhuntar"),
    ("kaza", "Kaza (Spiti Valley)", "Himachal Pradesh", "himachal_ladakh", 32.23, 78.07, 3800, True, ["adventure", "spiritual", "nature"], months(6, 9), [], months(11, 5), "budget", "High-desert valley with ancient monasteries.", ["spiti", "spiti valley"], None, None, None),
    ("leh", "Leh", "Ladakh", "himachal_ladakh", 34.16, 77.58, 3500, True, ["adventure", "spiritual", "nature"], months(5, 9), [], [], "mid", "High-altitude town and base for Ladakh.", ["ladakh"], "Environment/Red Cross fee", None, "Leh"),
    ("nubra", "Nubra Valley (Hunder)", "Ladakh", "himachal_ladakh", 34.57, 77.46, 3100, True, ["adventure", "nature", "desert"], months(5, 9), [], months(11, 4), "mid", "Dunes and monasteries north of Khardung La.", ["hunder", "diskit"], "Protected area permit", None, None),
    ("pangong", "Pangong Tso", "Ladakh", "himachal_ladakh", 33.75, 78.66, 4250, True, ["nature", "adventure"], months(5, 9), [], months(11, 4), "mid", "High-altitude lake straddling the border.", ["pangong lake", "pangong"], "Protected area permit", None, None),
    ("dalhousie", "Dalhousie", "Himachal Pradesh", "himachal_ladakh", 32.54, 75.97, 1970, True, ["hills", "heritage"], months(3, 6) + [9, 10], [], [], "budget", "Quiet colonial hill station near Khajjiar.", ["khajjiar"], None, "Pathankot", "Gaggal"),
    # ---- Northeast / Sikkim
    ("gangtok", "Gangtok", "Sikkim", "northeast_sikkim", 27.33, 88.61, 1650, True, ["hills", "culture", "spiritual"], months(3, 6) + [9, 10, 11], [], [], "mid", "Sikkim's hill capital with monasteries.", ["sikkim"], None, "New Jalpaiguri", "Bagdogra"),
    ("pelling", "Pelling", "Sikkim", "northeast_sikkim", 27.30, 88.24, 2150, True, ["hills", "nature", "spiritual"], months(3, 5) + [10, 11], [], [], "budget", "West Sikkim base with Kanchenjunga views.", [], None, "New Jalpaiguri", "Bagdogra"),
    ("lachung", "Lachung and Yumthang", "Sikkim", "northeast_sikkim", 27.69, 88.74, 2750, True, ["nature", "adventure"], months(3, 6) + [10, 11], [], [], "mid", "North Sikkim valley gateway to Yumthang.", ["yumthang", "north sikkim"], "Protected area permit", "New Jalpaiguri", "Bagdogra"),
    ("darjeeling", "Darjeeling", "West Bengal", "northeast_sikkim", 27.04, 88.26, 2040, True, ["hills", "heritage", "tea"], months(3, 5) + [10, 11], [], [], "mid", "Tea estates and the toy train.", [], None, "New Jalpaiguri", "Bagdogra"),
    ("guwahati", "Guwahati", "Assam", "northeast_sikkim", 26.14, 91.74, 55, False, ["spiritual", "city"], months(10, 4), [], [], "mid", "Gateway to the Northeast on the Brahmaputra.", [], None, "Guwahati", "Guwahati"),
    ("kaziranga", "Kaziranga National Park", "Assam", "northeast_sikkim", 26.58, 93.17, 80, False, ["wildlife", "nature"], months(11, 4), months(5, 10), [], "mid", "Home of the one-horned rhinoceros.", [], "Safari booking", "Furkating", "Jorhat"),
    ("shillong", "Shillong", "Meghalaya", "northeast_sikkim", 25.58, 91.89, 1500, True, ["hills", "culture", "food"], months(10, 5), [], [], "mid", "Khasi hills capital known for lakes and cafes.", [], None, None, "Shillong"),
    ("cherrapunji", "Cherrapunji (Sohra)", "Meghalaya", "northeast_sikkim", 25.27, 91.72, 1300, True, ["nature", "adventure"], months(10, 5), [], [], "budget", "Waterfalls and living root bridges.", ["sohra", "mawsynram"], None, None, "Shillong"),
    ("tawang", "Tawang", "Arunachal Pradesh", "northeast_sikkim", 27.59, 91.86, 2670, True, ["spiritual", "adventure", "nature"], months(3, 5) + [9, 10], [], months(12, 2), "mid", "Large Buddhist monastery town near the Bhutan border.", [], "Inner Line Permit", None, "Guwahati"),
    ("majuli", "Majuli", "Assam", "northeast_sikkim", 26.95, 94.17, 85, False, ["culture", "nature"], months(11, 3), months(7, 9), [], "budget", "River island with Vaishnavite satras.", [], None, "Jorhat", "Jorhat"),
    ("ziro", "Ziro Valley", "Arunachal Pradesh", "northeast_sikkim", 27.54, 93.83, 1500, True, ["culture", "nature"], months(3, 5) + [9, 10], [], [], "budget", "Apatani plateau of paddy fields and pine hills.", [], "Inner Line Permit", None, "Guwahati"),
]

# dest_id, name, lat, lon, category, minutes, effort, tags
A = [
    ("ahmedabad", "Sabarmati Ashram", 23.06, 72.58, "heritage", 90, "low", ["history", "culture"]),
    ("ahmedabad", "Adalaj Stepwell", 23.17, 72.58, "heritage", 75, "low", ["history", "architecture"]),
    ("bhuj", "Aina Mahal", 23.25, 69.66, "heritage", 75, "low", ["history", "architecture"]),
    ("bhuj", "Kutch Museum", 23.25, 69.67, "museum", 75, "low", ["history", "culture"]),
    ("dhordo", "White Rann viewpoint", 23.83, 69.68, "nature", 120, "low", ["nature", "photography"]),
    ("dhordo", "Hodka craft village", 23.78, 69.70, "craft", 90, "low", ["craft", "culture"]),
    ("dwarka", "Dwarkadhish Temple", 22.24, 68.97, "spiritual", 90, "low", ["spiritual"]),
    ("dwarka", "Bet Dwarka", 22.47, 69.10, "spiritual", 180, "moderate", ["spiritual", "boat"]),
    ("somnath", "Somnath Temple", 20.89, 70.40, "spiritual", 90, "low", ["spiritual", "history"]),
    ("somnath", "Triveni Sangam Ghat", 20.90, 70.41, "spiritual", 60, "low", ["spiritual"]),
    ("gir", "Gir jungle safari zone", 21.13, 70.79, "wildlife", 210, "moderate", ["wildlife", "safari"]),
    ("gir", "Devalia Safari Park", 21.12, 70.69, "wildlife", 120, "low", ["wildlife", "family"]),
    ("vadodara", "Laxmi Vilas Palace", 22.29, 73.19, "heritage", 120, "low", ["history", "architecture"]),
    ("vadodara", "Sayaji Baug", 22.31, 73.19, "park", 90, "low", ["family", "nature"]),
    ("kevadia", "Statue of Unity viewing gallery", 21.84, 73.72, "heritage", 180, "low", ["family", "history"]),
    ("kevadia", "Valley of Flowers Kevadia", 21.86, 73.74, "park", 90, "low", ["nature", "family"]),
    ("saputara", "Saputara Lake", 20.58, 73.75, "lake", 75, "low", ["nature", "family"]),
    ("saputara", "Sunset Point Saputara", 20.57, 73.74, "viewpoint", 60, "low", ["nature", "photography"]),
    ("junagadh", "Uparkot Fort", 21.53, 70.47, "heritage", 120, "moderate", ["history", "architecture"]),
    ("junagadh", "Girnar ropeway and temples", 21.50, 70.51, "spiritual", 240, "high", ["spiritual", "trekking"]),
    ("jaipur", "Amer Fort", 26.99, 75.85, "heritage", 150, "moderate", ["history", "architecture"]),
    ("jaipur", "City Palace Jaipur", 26.93, 75.82, "heritage", 120, "low", ["history", "architecture"]),
    ("jaipur", "Hawa Mahal", 26.92, 75.83, "heritage", 45, "low", ["architecture", "photography"]),
    ("jodhpur", "Mehrangarh Fort", 26.30, 73.02, "heritage", 150, "moderate", ["history", "architecture"]),
    ("jodhpur", "Jaswant Thada", 26.30, 73.04, "heritage", 45, "low", ["history", "architecture"]),
    ("udaipur", "City Palace Udaipur", 24.58, 73.68, "heritage", 120, "low", ["history", "architecture"]),
    ("udaipur", "Lake Pichola boat ride", 24.57, 73.68, "lake", 60, "low", ["lakes", "romantic"]),
    ("jaisalmer", "Jaisalmer Fort", 26.91, 70.91, "heritage", 120, "moderate", ["history", "architecture"]),
    ("jaisalmer", "Sam sand dunes", 26.83, 70.51, "desert", 180, "moderate", ["desert", "photography"]),
    ("bikaner", "Junagarh Fort", 28.02, 73.31, "heritage", 120, "low", ["history", "architecture"]),
    ("bikaner", "Karni Mata Temple, Deshnoke", 27.79, 73.34, "spiritual", 75, "low", ["spiritual", "culture"]),
    ("pushkar", "Pushkar Lake ghats", 26.49, 74.55, "spiritual", 90, "low", ["spiritual", "culture"]),
    ("pushkar", "Brahma Temple", 26.49, 74.56, "spiritual", 45, "low", ["spiritual"]),
    ("mount_abu", "Dilwara Jain Temples", 24.61, 72.71, "spiritual", 90, "low", ["spiritual", "architecture"]),
    ("mount_abu", "Nakki Lake", 24.59, 72.71, "lake", 60, "low", ["nature", "family"]),
    ("ranthambore", "Ranthambore safari zone", 26.02, 76.50, "wildlife", 210, "moderate", ["wildlife", "safari"]),
    ("ranthambore", "Ranthambore Fort", 25.99, 76.46, "heritage", 120, "moderate", ["history", "architecture"]),
    ("chittorgarh", "Chittorgarh Fort", 24.89, 74.65, "heritage", 180, "moderate", ["history", "architecture"]),
    ("chittorgarh", "Vijay Stambh", 24.89, 74.65, "heritage", 45, "low", ["history"]),
    ("bundi", "Taragarh Fort", 25.45, 75.64, "heritage", 120, "moderate", ["history", "architecture"]),
    ("bundi", "Raniji ki Baori", 25.44, 75.65, "heritage", 45, "low", ["history", "architecture"]),
    ("shimla", "The Ridge and Mall Road", 31.10, 77.17, "city", 90, "low", ["family", "shopping"]),
    ("shimla", "Jakhu Temple", 31.10, 77.18, "spiritual", 90, "moderate", ["spiritual", "viewpoint"]),
    ("manali", "Hadimba Temple", 32.25, 77.18, "spiritual", 60, "low", ["spiritual", "culture"]),
    ("manali", "Solang Valley", 32.32, 77.16, "adventure", 180, "moderate", ["adventure", "snow"]),
    ("dharamshala", "Tsuglagkhang Complex", 32.23, 76.32, "spiritual", 90, "low", ["spiritual", "culture"]),
    ("dharamshala", "Bhagsu Waterfall", 32.25, 76.33, "nature", 120, "moderate", ["nature", "trekking"]),
    ("kasol", "Manikaran Sahib", 32.03, 77.35, "spiritual", 120, "low", ["spiritual", "culture"]),
    ("kasol", "Kheerganga trek", 32.02, 77.46, "trek", 480, "high", ["trekking", "adventure"]),
    ("kaza", "Key Monastery", 32.30, 78.01, "spiritual", 90, "moderate", ["spiritual", "culture"]),
    ("kaza", "Kibber village", 32.33, 78.01, "village", 90, "moderate", ["culture", "nature"]),
    ("leh", "Leh Palace", 34.16, 77.59, "heritage", 90, "moderate", ["history", "architecture"]),
    ("leh", "Shanti Stupa", 34.17, 77.57, "spiritual", 60, "moderate", ["spiritual", "viewpoint"]),
    ("leh", "Thiksey Monastery", 34.06, 77.67, "spiritual", 90, "moderate", ["spiritual", "culture"]),
    ("nubra", "Hunder sand dunes", 34.58, 77.47, "desert", 120, "low", ["desert", "camel"]),
    ("nubra", "Diskit Monastery", 34.55, 77.56, "spiritual", 75, "moderate", ["spiritual", "culture"]),
    ("pangong", "Pangong lakeshore", 33.75, 78.66, "nature", 180, "low", ["nature", "photography"]),
    ("pangong", "Spangmik village", 33.72, 78.66, "village", 60, "low", ["culture", "nature"]),
    ("dalhousie", "Khajjiar meadow", 32.55, 76.06, "nature", 120, "low", ["nature", "family"]),
    ("dalhousie", "Subhash Baoli", 32.53, 75.97, "nature", 60, "low", ["nature", "history"]),
    ("gangtok", "Rumtek Monastery", 27.29, 88.56, "spiritual", 90, "low", ["spiritual", "culture"]),
    ("gangtok", "MG Marg", 27.33, 88.61, "city", 90, "low", ["shopping", "food"]),
    ("pelling", "Pemayangtse Monastery", 27.30, 88.25, "spiritual", 75, "moderate", ["spiritual", "culture"]),
    ("pelling", "Khecheopalri Lake", 27.35, 88.19, "lake", 90, "moderate", ["nature", "spiritual"]),
    ("lachung", "Yumthang Valley", 27.82, 88.70, "nature", 180, "moderate", ["nature", "photography"]),
    ("lachung", "Lachung Monastery", 27.69, 88.74, "spiritual", 60, "low", ["spiritual", "culture"]),
    ("darjeeling", "Darjeeling Himalayan Railway joyride", 27.04, 88.26, "heritage", 120, "low", ["heritage", "family"]),
    ("darjeeling", "Tiger Hill sunrise", 27.00, 88.28, "viewpoint", 150, "low", ["nature", "photography"]),
    ("guwahati", "Kamakhya Temple", 26.17, 91.71, "spiritual", 120, "moderate", ["spiritual", "culture"]),
    ("guwahati", "Brahmaputra riverfront", 26.18, 91.75, "city", 75, "low", ["nature", "family"]),
    ("kaziranga", "Central Range jeep safari", 26.60, 93.38, "wildlife", 210, "moderate", ["wildlife", "safari"]),
    ("kaziranga", "Kaziranga elephant ride zone", 26.66, 93.35, "wildlife", 90, "low", ["wildlife", "family"]),
    ("shillong", "Ward's Lake", 25.57, 91.88, "lake", 60, "low", ["nature", "family"]),
    ("shillong", "Don Bosco Museum", 25.57, 91.88, "museum", 90, "low", ["culture", "history"]),
    ("cherrapunji", "Nohkalikai Falls", 25.28, 91.69, "nature", 90, "low", ["nature", "photography"]),
    ("cherrapunji", "Double Decker Living Root Bridge", 25.25, 91.73, "trek", 300, "high", ["trekking", "nature"]),
    ("tawang", "Tawang Monastery", 27.59, 91.86, "spiritual", 90, "moderate", ["spiritual", "culture"]),
    ("tawang", "Sela Pass", 27.50, 92.10, "nature", 120, "moderate", ["nature", "adventure"]),
    ("majuli", "Auniati Satra", 26.97, 94.20, "culture", 90, "low", ["culture", "spiritual"]),
    ("majuli", "Mishing village visit", 26.95, 94.15, "village", 120, "low", ["culture", "nature"]),
    ("ziro", "Apatani villages", 27.54, 93.83, "village", 150, "low", ["culture", "nature"]),
    ("ziro", "Talley Valley", 27.55, 93.90, "nature", 180, "moderate", ["nature", "trekking"]),
]


def build() -> None:
    """Write seed and fixture JSON files."""
    atts: dict[str, list[dict]] = {}
    for did, name, lat, lon, cat, mins, eff, tags in A:
        n = len(atts.setdefault(did, [])) + 1
        atts[did].append({
            "id": f"{did}-a{n}", "destination_id": did, "name": name, "lat": lat, "lon": lon,
            "category": cat, "duration_min": mins, "effort": eff, "tags": tags,
            "entry_fee_inr": None, "open_time": None, "close_time": None,
            "closed_weekdays": [], "needs_verification": True,
        })
    dests, hubs = [], {}
    for (did, name, state, region, lat, lon, alt, hill, cats, best, closed, rclosed, tier, tag, aliases, permit, rail, air) in D:
        dests.append({
            "id": did, "name": name, "state": state, "region": region, "lat": lat, "lon": lon,
            "altitude_m": alt, "hill_roads": hill, "categories": cats, "best_months": sorted(set(best)),
            "closed_months": closed, "road_closed_months": rclosed, "price_tier": tier, "tagline": tag,
            "aliases": aliases,
            "permit": ({"required": True, "name": permit, "lead_time_days": None, "needs_verification": True,
                        "source_url": "OFFICIAL_SOURCE_PLACEHOLDER"} if permit else None),
            "attractions": atts.get(did, []), "needs_verification": True,
            "source_url": f"https://en.wikivoyage.org/wiki/{name.split(' (')[0].split(' and ')[0].replace(' ', '_')}",
            "source_tier": "community",
        })
        hubs[did] = {"rail": rail, "air": air}
    (ROOT / "data/seed").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/fixtures").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/seed/destinations.json").write_text(json.dumps(dests, indent=1, ensure_ascii=False), encoding="utf-8")
    (ROOT / "data/fixtures/transport_hubs.json").write_text(json.dumps(hubs, indent=1), encoding="utf-8")
    print(f"{len(dests)} destinations, {sum(len(v) for v in atts.values())} attractions")


if __name__ == "__main__":
    build()
