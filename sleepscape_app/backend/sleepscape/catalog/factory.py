"""Declarative factory catalog. Playback uses a bundled loop when one exists."""

from sleepscape.audio.constants import gain_to_slider
from sleepscape.catalog.third_party import license_id_for, ui_credit


def _noise(color: str, gain: float = 0.55, lfo_hz: float = 0.0, lfo_depth: float = 0.0) -> dict:
    layer: dict = {"type": "noise", "color": color, "gain": gain}
    if lfo_hz:
        layer["lfo_hz"] = lfo_hz
        layer["lfo_depth"] = lfo_depth
    return {"layers": [layer]}


def _rain(rate: float, body: float = 0.28, color: str = "pink", brightness: float = 0.85) -> dict:
    return {
        "layers": [
            {"type": "noise", "color": color, "gain": body, "lfo_hz": 0.08, "lfo_depth": 0.3},
            {"type": "droplets", "rate_hz": rate, "gain": 0.28, "decay_ms": 45, "brightness": brightness},
        ]
    }


def _surf(gain: float, period_min: float, period_max: float, break_gain: float) -> dict:
    return {
        "layers": [
            {
                "type": "surf",
                "gain": gain,
                "period_min": period_min,
                "period_max": period_max,
                "break_gain": break_gain,
            }
        ]
    }


GREY_NOTE = (
    "White noise shaped by the inverse of the IEC 61672-1 A-weighting curve, "
    "with a guard band below 80 Hz and above 14 kHz. This is an equal-loudness "
    "approximation, not a full ISO 226 phon curve."
)


def factory_categories() -> list[dict]:
    rows = [
        ("cat_noise", "Ruido", "Noise", "waveform", 10),
        ("cat_water", "Agua", "Water", "waves", 20),
        ("cat_weather", "Clima", "Weather", "weather-windy", 30),
        ("cat_nature", "Naturaleza", "Nature", "tree", 40),
        ("cat_home", "Hogar", "Home", "home", 50),
        ("cat_transport", "Transporte", "Transport", "train", 60),
        ("cat_human", "Sonidos humanos", "Human sounds", "account-voice", 70),
        ("cat_places", "Ambientes", "Places", "sofa", 80),
        ("cat_music", "Música", "Music", "music", 90),
    ]
    return [
        {"id": item[0], "name": item[1], "name_en": item[2], "icon": item[3], "sort_order": item[4], "origin": "factory"}
        for item in rows
    ]


def _src(
    source_id: str,
    category_id: str,
    name: str,
    name_en: str,
    icon: str,
    description: str,
    description_en: str,
    recipe: dict,
    sort_order: int,
    *,
    space: tuple[float, float] | None = None,
) -> dict:
    if space is not None:
        recipe = dict(recipe)
        recipe["space"] = {"mix": space[0], "size": space[1]}
    credit = ui_credit(source_id)
    if credit is not None:
        description, description_en = credit
    return {
        "id": source_id,
        "category_id": category_id,
        "name": name,
        "name_en": name_en,
        "icon": icon,
        "description": description,
        "description_en": description_en,
        "type": "procedural",
        "origin": "factory",
        "recipe": recipe,
        "sort_order": sort_order,
        "license_id": license_id_for(source_id),
    }


def factory_sources() -> list[dict]:
    noise = [
        _src("src_white", "cat_noise", "Ruido blanco", "White noise", "waveform", "Densidad espectral plana.", "Flat spectral density.", _noise("white"), 1),
        _src("src_pink", "cat_noise", "Ruido rosa", "Pink noise", "waveform", "Energía proporcional a 1/f.", "Energy proportional to 1/f.", _noise("pink"), 2),
        _src("src_brown", "cat_noise", "Ruido marrón", "Brown noise", "waveform", "Energía proporcional a 1/f², con integrador amortiguado.", "Energy proportional to 1/f², using a band-limited shaper rather than a free random walk.", _noise("brown"), 3),
        _src("src_blue", "cat_noise", "Ruido azul", "Blue noise", "waveform", "Energía proporcional a f.", "Energy proportional to f.", _noise("blue"), 4),
        _src("src_violet", "cat_noise", "Ruido violeta", "Violet noise", "waveform", "Energía proporcional a f².", "Energy proportional to f².", _noise("violet"), 5),
        _src("src_grey", "cat_noise", "Ruido gris", "Grey noise", "waveform", GREY_NOTE, GREY_NOTE, _noise("grey", 0.4), 6),
    ]
    water = [
        _src("src_rain_soft", "cat_water", "Lluvia", "Rain", "weather-rainy", "Lluvia ligera con gotas espaciadas.", "Light rain with sparse drops.", _rain(1.5, 0.22), 1),
        _src("src_rain_heavy", "cat_water", "Lluvia intensa", "Heavy rain", "weather-pouring", "Lluvia densa.", "Dense rain.", _rain(8.0, 0.4), 2),
        _src("src_rain_window", "cat_water", "Lluvia sobre una ventana", "Rain on a window", "window-closed", "Gotas más brillantes sobre un fondo grave.", "Brighter drops over a low bed.", _rain(3.0, 0.18, "brown", 1.0), 3, space=(0.12, 0.18)),
        _src("src_rain_roof", "cat_water", "Lluvia sobre un techo", "Rain on a roof", "home-roof", "Gotas secas y un rumor grave.", "Dry drops and a low rumble.", _rain(5.0, 0.3, "brown", 0.7), 4, space=(0.16, 0.28)),
        _src("src_drops", "cat_water", "Gotas de agua", "Water drops", "water", "Gotas aisladas.", "Isolated drops.", {"layers": [{"type": "droplets", "rate_hz": 0.7, "gain": 0.35, "decay_ms": 80, "brightness": 1.0}]}, 5),
        _src("src_brook", "cat_water", "Arroyo", "Brook", "waves", "Flujo agudo y burbujeo.", "Bright flow and bubbles.", _rain(6.0, 0.2, "pink", 0.95), 6),
        _src("src_river", "cat_water", "Río", "River", "waves", "Caudal más grave.", "A lower, wider flow.", _rain(4.0, 0.38, "brown", 0.4), 7),
        _src("src_waterfall", "cat_water", "Cascada", "Waterfall", "waves", "Ruido amplio y constante.", "Broad steady noise.", _noise("pink", 0.5, 0.05, 0.15), 8),
        _src("src_waves", "cat_water", "Olas", "Waves", "waves", "La ola crece, rompe y se retira.", "The wave rises, breaks and recedes.", _surf(0.42, 7.0, 12.0, 0.22), 9, space=(0.16, 0.5)),
        _src("src_rough_sea", "cat_water", "Mar agitado", "Rough sea", "waves", "Olas más cortas y con más rompiente.", "Shorter waves and a harder break.", _surf(0.5, 5.0, 8.0, 0.4), 10, space=(0.2, 0.62)),
    ]
    weather = [
        _src("src_wind_soft", "cat_weather", "Viento", "Wind", "weather-windy", "Soplo lento.", "A slow gust.", _noise("pink", 0.3, 0.05, 0.45), 1),
        _src("src_wind_strong", "cat_weather", "Viento intenso", "Strong wind", "weather-windy", "Ráfagas marcadas.", "Stronger gusts.", _noise("white", 0.28, 0.15, 0.7), 2),
        _src("src_storm_far", "cat_weather", "Tormenta", "Storm", "weather-lightning", "Viento grave y truenos espaciados.", "Low wind and sparse thunder.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.3, "lfo_hz": 0.04, "lfo_depth": 0.4}, {"type": "droplets", "rate_hz": 0.08, "gain": 0.45, "decay_ms": 700, "brightness": 0.1}]}, 3, space=(0.34, 0.85)),
        _src("src_storm_rain", "cat_weather", "Tormenta con lluvia", "Storm with rain", "weather-lightning-rainy", "Lluvia, viento y truenos.", "Rain, wind and thunder.", {"layers": [{"type": "noise", "color": "pink", "gain": 0.28, "lfo_hz": 0.1, "lfo_depth": 0.35}, {"type": "droplets", "rate_hz": 7.0, "gain": 0.28, "decay_ms": 40}, {"type": "droplets", "rate_hz": 0.05, "gain": 0.4, "decay_ms": 900, "brightness": 0.05}]}, 4, space=(0.3, 0.8)),
        _src("src_leaves", "cat_weather", "Hojas movidas por el viento", "Leaves in the wind", "leaf", "Crujido irregular.", "Irregular rustle.", _noise("white", 0.18, 0.3, 0.8), 5),
    ]
    nature = [
        _src("src_forest", "cat_nature", "Bosque", "Forest", "tree", "Aire y vida lejana.", "Air and distant life.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.18, "lfo_hz": 0.07, "lfo_depth": 0.3}, {"type": "chirps", "rate_hz": 0.35, "f_start": 1800, "f_end": 4200, "gain": 0.12}]}, 1, space=(0.28, 0.72)),
        _src("src_birds", "cat_nature", "Pájaros", "Birds", "bird", "Frases cortas.", "Short phrases.", {"layers": [{"type": "chirps", "rate_hz": 0.55, "f_start": 2000, "f_end": 5000, "gain": 0.2}]}, 2, space=(0.26, 0.66)),
        _src("src_crickets", "cat_nature", "Grillos", "Crickets", "bug", "Ráfagas de pulsos agudos.", "Bursts of high pulses.", {"layers": [{"type": "ticks", "timbre": "pulse", "rate_hz": 0.45, "freq": 4400, "gain": 0.14, "decay_ms": 12, "pulses": 8, "pulse_hz": 34}]}, 3, space=(0.18, 0.45)),
        _src("src_cicadas", "cat_nature", "Cigarras", "Cicadas", "bug", "Zumbido continuo.", "A continuous buzz.", _noise("white", 0.12, 8.0, 0.6), 4),
        _src("src_night_forest", "cat_nature", "Bosque nocturno", "Night forest", "weather-night", "Grillos y aire.", "Crickets and air.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.16}, {"type": "ticks", "timbre": "pulse", "rate_hz": 0.35, "freq": 3900, "gain": 0.1, "decay_ms": 12, "pulses": 6, "pulse_hz": 28}]}, 5, space=(0.3, 0.75)),
        _src("src_jungle", "cat_nature", "Selva", "Jungle", "palm-tree", "Varias capas de vida.", "Several layers of life.", {"layers": [{"type": "noise", "color": "pink", "gain": 0.16, "lfo_hz": 0.1, "lfo_depth": 0.3}, {"type": "chirps", "rate_hz": 0.5, "f_start": 900, "f_end": 2500, "gain": 0.12}, {"type": "ticks", "timbre": "pulse", "rate_hz": 0.6, "freq": 2800, "gain": 0.08, "decay_ms": 12, "pulses": 5, "pulse_hz": 22}]}, 6, space=(0.32, 0.8)),
        _src("src_frogs", "cat_nature", "Ranas", "Frogs", "bug", "Dos croares graves.", "Two low croaks.", {"layers": [{"type": "ticks", "timbre": "croak", "rate_hz": 0.4, "freq": 240, "gain": 0.28, "decay_ms": 180}]}, 7, space=(0.22, 0.4)),
    ]
    home = [
        _src("src_fan", "cat_home", "Ventilador", "Fan", "fan", "Ruido de aire y un tono de aspas.", "Air noise and a blade tone.", {"layers": [{"type": "noise", "color": "pink", "gain": 0.28, "lfo_hz": 12.0, "lfo_depth": 0.15}, {"type": "tone", "frequency": 58, "gain": 0.04}]}, 1),
        _src("src_ac", "cat_home", "Aire acondicionado", "Air conditioner", "air-conditioner", "Banda más estrecha que el ventilador.", "A narrower band than the fan.", {"layers": [{"type": "noise", "color": "pink", "gain": 0.22, "lfo_hz": 0.2, "lfo_depth": 0.1}, {"type": "tone", "frequency": 90, "gain": 0.03}]}, 2),
        _src("src_washer", "cat_home", "Lavarropas", "Washing machine", "washing-machine", "Giro y golpes suaves.", "A spin and soft knocks.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.22, "lfo_hz": 0.4, "lfo_depth": 0.4}, {"type": "ticks", "timbre": "impact", "rate_hz": 0.5, "freq": 120, "gain": 0.1, "decay_ms": 90}]}, 3, space=(0.14, 0.22)),
        _src("src_dryer", "cat_home", "Secarropas", "Clothes dryer", "tumble-dryer", "Giro más agudo.", "A brighter tumble.", {"layers": [{"type": "noise", "color": "white", "gain": 0.16, "lfo_hz": 0.6, "lfo_depth": 0.35}, {"type": "ticks", "timbre": "impact", "rate_hz": 1.2, "freq": 420, "gain": 0.07, "decay_ms": 40}]}, 4, space=(0.12, 0.2)),
        _src("src_fire", "cat_home", "Chimenea", "Fireplace", "fireplace", "Crepitar.", "Crackling.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.12}, {"type": "droplets", "rate_hz": 3.0, "gain": 0.26, "decay_ms": 30, "brightness": 1.0}]}, 5, space=(0.2, 0.28)),
        _src("src_clock", "cat_home", "Reloj", "Clock", "clock-outline", "Un clic por segundo.", "One click per second.", {"layers": [{"type": "ticks", "timbre": "click", "rate_hz": 1.0, "freq": 2400, "gain": 0.14, "decay_ms": 14}]}, 6),
        _src("src_humidifier", "cat_home", "Humidificador", "Humidifier", "air-humidifier", "Soplo constante.", "A steady hush.", _noise("pink", 0.2, 0.3, 0.1), 7),
    ]
    transport = [
        _src("src_train", "cat_transport", "Tren", "Train", "train", "Golpes graves y rumor.", "Low clacks and a rumble.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.25}, {"type": "ticks", "timbre": "impact", "rate_hz": 2.2, "freq": 90, "gain": 0.16, "decay_ms": 70}]}, 1, space=(0.24, 0.38)),
        _src("src_plane", "cat_transport", "Avión", "Airplane", "airplane", "Banda ancha estable.", "A steady wide band.", _noise("pink", 0.32, 0.03, 0.1), 2),
        _src("src_car", "cat_transport", "Interior de automóvil", "Car interior", "car", "Rodadura grave.", "Low road noise.", _noise("brown", 0.3, 0.15, 0.2), 3),
        _src("src_engine_far", "cat_transport", "Motor lejano", "Distant engine", "engine", "Un tono bajo lejano.", "A distant low tone.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.12}, {"type": "tone", "frequency": 42, "gain": 0.05}]}, 4),
        _src("src_night_carriage", "cat_transport", "Vagón nocturno", "Night carriage", "train-variant", "Tren más suave.", "A softer train.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.18}, {"type": "ticks", "timbre": "impact", "rate_hz": 1.4, "freq": 70, "gain": 0.1, "decay_ms": 90}]}, 5, space=(0.26, 0.42)),
        _src("src_boat", "cat_transport", "Barco", "Boat", "ferry", "Motor de un barco.", "A boat engine.", _noise("brown", 0.28, 0.08, 0.2), 6),
    ]
    human = [
        _src("src_breath_calm", "cat_human", "Respiración tranquila", "Calm breathing", "weather-windy", "Ciclo lento. No es una grabación de una persona.", "A slow cycle. This is not a recording of a person.", {"layers": [{"type": "breath", "period_s": 5.2, "gain": 0.45, "color": "pink"}]}, 1),
        _src("src_breath_deep", "cat_human", "Respiración profunda", "Deep breathing", "weather-windy", "Ciclo más largo.", "A longer cycle.", {"layers": [{"type": "breath", "period_s": 7.5, "gain": 0.5, "inhale_ratio": 0.38, "color": "brown"}]}, 2),
        _src("src_snore", "cat_human", "Ronquidos suaves", "Soft snoring", "sleep", "Respiración irregular y más grave.", "An irregular, lower breath.", {"layers": [{"type": "breath", "period_s": 4.0, "gain": 0.4, "inhale_ratio": 0.3, "color": "brown"}]}, 3),
        _src("src_heartbeat", "cat_human", "Latidos", "Heartbeat", "heart-pulse", "Dos golpes por ciclo.", "Two thumps per cycle.", {"layers": [{"type": "heartbeat", "bpm": 58, "gain": 0.35}]}, 4),
        _src("src_murmur", "cat_human", "Murmullo lejano", "Distant murmur", "account-voice", "Voces sin palabras, hechas con ruido modulado.", "Wordless voices made from modulated noise.", _noise("pink", 0.16, 1.5, 0.55), 5),
        _src("src_hiss", "cat_human", "Siseo suave", "Soft hiss", "wave", "Un soplo agudo y bajo.", "A quiet bright hush.", _noise("white", 0.12), 6),
    ]
    places = [
        _src("src_library", "cat_places", "Biblioteca", "Library", "library", "Sala muy baja con un roce ocasional.", "A very quiet room with an occasional rustle.", {"layers": [{"type": "noise", "color": "brown", "gain": 0.06}, {"type": "droplets", "rate_hz": 0.05, "gain": 0.1, "decay_ms": 40, "brightness": 0.8}]}, 1, space=(0.2, 0.4)),
        _src("src_cafe", "cat_places", "Cafetería", "Cafe", "coffee", "Murmullo y vajilla.", "Murmur and crockery.", {"layers": [{"type": "noise", "color": "pink", "gain": 0.16, "lfo_hz": 0.4, "lfo_depth": 0.35}, {"type": "droplets", "rate_hz": 0.4, "gain": 0.16, "decay_ms": 30, "brightness": 1.0}]}, 2, space=(0.3, 0.55)),
        _src("src_house", "cat_places", "Interior de una casa", "House interior", "home", "Ambiente doméstico bajo.", "A low domestic room tone.", _noise("brown", 0.1, 0.05, 0.2), 3),
        _src("src_quiet_room", "cat_places", "Habitación silenciosa", "Quiet room", "bed", "Casi silencio, con un tono de sala muy bajo.", "Near silence, with a very low room tone.", _noise("brown", 0.04), 4),
        _src("src_city", "cat_places", "Ciudad", "City", "city", "Calle con tráfico lejano.", "A street with distant traffic.", _noise("pink", 0.16, 0.12, 0.25), 5),
    ]
    music = [
        _src("src_piano", "cat_music", "Piano suave", "Soft piano", "piano", "Notas pentatónicas con armónicos. No es una grabación.", "Generated pentatonic notes with harmonics. Not a recording.", {"layers": [{"type": "melody", "program": "piano", "gain": 0.22}]}, 1, space=(0.22, 0.36)),
        _src("src_classical", "cat_music", "Música clásica tranquila", "Quiet classical", "violin", "Arpegio lento original. No es una obra grabada.", "An original slow arpeggio. Not a recorded work.", {"layers": [{"type": "melody", "program": "classical", "gain": 0.2}]}, 2, space=(0.24, 0.42)),
        _src("src_ambient", "cat_music", "Música ambiental", "Ambient music", "music-note", "Notas largas superpuestas.", "Long overlapping notes.", {"layers": [{"type": "melody", "program": "ambient", "gain": 0.18}]}, 3, space=(0.28, 0.55)),
        _src("src_lullaby", "cat_music", "Canciones de cuna", "Lullabies", "music-box", "Melodía original breve. No es una grabación de dominio público ni ajena.", "A short original melody. It is not someone else's recording.", {"layers": [{"type": "melody", "program": "lullaby", "gain": 0.18}]}, 4, space=(0.2, 0.32)),
    ]
    return noise + water + weather + nature + home + transport + human + places + music


def _gain(source_id: str, linear: float) -> dict:
    return {"source_id": source_id, "gain": linear, "slider": gain_to_slider(linear)}


def factory_presets() -> list[dict]:
    return [
        {"id": "preset_sleep", "name": "Dormir", "name_en": "Sleep", "icon": "moon-waning-crescent", "description": "Marrón, lluvia y respiración.", "description_en": "Brown noise, rain and breathing.", "master_gain": 0.15, "sources": [_gain("src_brown", 0.20), _gain("src_rain_soft", 0.12), _gain("src_breath_calm", 0.08)]},
        {"id": "preset_nap", "name": "Siesta", "name_en": "Nap", "icon": "white-balance-sunny", "description": "Rosa y ventilador.", "description_en": "Pink noise and a fan.", "master_gain": 0.16, "sources": [_gain("src_pink", 0.18), _gain("src_fan", 0.12)]},
        {"id": "preset_rain_night", "name": "Noche de lluvia", "name_en": "Rainy night", "icon": "weather-rainy", "description": "Lluvia intensa y tormenta.", "description_en": "Heavy rain and a storm.", "master_gain": 0.16, "sources": [_gain("src_rain_heavy", 0.16), _gain("src_storm_far", 0.08)]},
        {"id": "preset_night_forest", "name": "Bosque nocturno", "name_en": "Night forest", "icon": "tree", "description": "Bosque de noche.", "description_en": "A night forest.", "master_gain": 0.15, "sources": [_gain("src_night_forest", 0.22)]},
        {"id": "preset_fan", "name": "Ventilador", "name_en": "Fan", "icon": "fan", "description": "Solo el ventilador.", "description_en": "Fan only.", "master_gain": 0.18, "sources": [_gain("src_fan", 0.25)]},
        {"id": "preset_train", "name": "Viaje en tren", "name_en": "Train ride", "icon": "train", "description": "Vagón nocturno.", "description_en": "A night carriage.", "master_gain": 0.16, "sources": [_gain("src_night_carriage", 0.22)]},
        {"id": "preset_music_rain", "name": "Música y lluvia", "name_en": "Music and rain", "icon": "music", "description": "Piano y lluvia suave.", "description_en": "Piano and soft rain.", "master_gain": 0.15, "sources": [_gain("src_piano", 0.12), _gain("src_rain_soft", 0.14)]},
        {"id": "preset_relax", "name": "Relajación", "name_en": "Relaxation", "icon": "spa", "description": "Olas y respiración.", "description_en": "Waves and breathing.", "master_gain": 0.14, "sources": [_gain("src_waves", 0.16), _gain("src_breath_deep", 0.1)]},
        {"id": "preset_focus", "name": "Concentración", "name_en": "Focus", "icon": "head-snowflake", "description": "Rosa bajo.", "description_en": "Quiet pink noise.", "master_gain": 0.14, "sources": [_gain("src_pink", 0.16)]},
        {"id": "preset_quiet", "name": "Silencio acompañado", "name_en": "Accompanied silence", "icon": "volume-low", "description": "Habitación silenciosa.", "description_en": "A quiet room.", "master_gain": 0.12, "sources": [_gain("src_quiet_room", 0.2), _gain("src_brown", 0.05)]},
    ]


PROCEDURAL_LICENSE = {
    "id": "lic_procedural",
    "name": "SleepScape procedural generator",
    "author": "SleepScape contributors",
    "origin": "Generated inside SleepScape and stored as a loop. This scene is not a third-party recording.",
    "url": "",
    "license": "Apache-2.0",
    "attribution_required": False,
    "attribution": "No attribution required for these generated sounds.",
}
