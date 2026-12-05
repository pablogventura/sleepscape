"""Acoustic guidance shown by the calibration assistant.

The numbers below are citations, not a promise that a given slider position is safe.
dBFS is a digital level. The volume reported by a Cast device is not a sound
pressure level. A digital limiter cannot measure the level at a child's ear.
"""

CALIBRATION = {
    "es": {
        "title": "Calibración acústica",
        "points": [
            "dBFS no es dBA. El número del deslizador no dice cuántos decibelios hay en la habitación.",
            "El volumen que muestra Google Home no es una medida de presión sonora.",
            "El limitador digital evita que la mezcla supere un techo interno. No garantiza una exposición segura.",
            "El nivel real hay que medirlo a la altura de la cabeza del niño, con un medidor, en el lugar donde duerme.",
            "Conviene el volumen más bajo que cumpla el propósito, y limitar el tiempo.",
            "No apoyes el parlante en la cuna ni en la baranda.",
        ],
        "reference": (
            "Hugh y colaboradores midieron 14 máquinas de sueño infantil al máximo y todas superaron "
            "50 dBA a 30 cm, el límite que citan para nurseries hospitalarias. Tres superaron 85 dBA a esa "
            "distancia (Pediatrics, 2014). Recomiendan alejar el equipo, no ponerlo en la cuna, usar el "
            "volumen más bajo y acortar el uso. La Academia Americana de Pediatría, en su informe de 2023, "
            "repite esa prudencia y aclara que el límite laboral de 85 dBA durante 8 horas no aplica a bebés. "
            "SleepScape toma esa distancia y ese volumen mínimo como referencia conservadora, no como garantía."
        ),
        "sources": [
            "Hugh SC et al. Infant sleep machines and hazardous sound pressure levels. Pediatrics. 2014;133(4):677-681.",
            "Balk SJ et al. Preventing excessive noise exposure in infants, children, and adolescents. Pediatrics. 2023;152(5):e2023063752.",
        ],
    },
    "en": {
        "title": "Acoustic calibration",
        "points": [
            "dBFS is not dBA. A slider position does not say how loud the room is.",
            "The volume reported by a Google Home is not a sound pressure level.",
            "The digital limiter keeps the mix under an internal ceiling. It does not make exposure safe.",
            "Measure the real level at the child's head, where the child sleeps.",
            "Use the lowest volume that still helps, and limit how long it plays.",
            "Do not place the speaker on the crib or on the crib rail.",
        ],
        "reference": (
            "Hugh and colleagues measured 14 infant sleep machines at maximum volume. All of them exceeded "
            "50 dBA at 30 cm, the hospital-nursery limit cited in the paper, and three exceeded 85 dBA at that "
            "distance (Pediatrics, 2014). They recommend keeping the machine far from the infant, never on the "
            "crib, at the lowest volume, and for a short time. The American Academy of Pediatrics restated that "
            "caution in 2023 and noted that the occupational 85 dBA over 8 hours is not a limit for infants. "
            "SleepScape uses that distance and that minimum volume as a conservative reference, not as a guarantee."
        ),
        "sources": [
            "Hugh SC et al. Infant sleep machines and hazardous sound pressure levels. Pediatrics. 2014;133(4):677-681.",
            "Balk SJ et al. Preventing excessive noise exposure in infants, children, and adolescents. Pediatrics. 2023;152(5):e2023063752.",
        ],
    },
}
