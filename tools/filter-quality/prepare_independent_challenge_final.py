#!/usr/bin/env python3
"""Third public challenge, selected after the v2 code decision and before evaluation."""
from pathlib import Path
import prepare_independent_challenge as acquisition

# b6e2dca22a0f02a13852c2d22837b174ea9fede4 was frozen before these sources.
# All source/label choices precede any candidate filter inference on this set.
acquisition.ROOT = Path("/srv/pureline-poc/quality-20261128/independent-challenge-final")
acquisition.ID_PREFIX = "final"
acquisition.SEEDS = [
    [
        "Simon & Garfunkel",
        "allow",
        "group"
    ],
    [
        "The Everly Brothers",
        "allow",
        "group"
    ],
    [
        "The Beach Boys",
        "allow",
        "group"
    ],
    [
        "Kraftwerk",
        "allow",
        "group"
    ],
    [
        "Louis Armstrong",
        "allow",
        "portrait"
    ],
    [
        "Blue whale",
        "allow",
        "nature"
    ],
    [
        "African bush elephant",
        "allow",
        "nature"
    ],
    [
        "Rainbow",
        "allow",
        "nature"
    ],
    [
        "Aurora",
        "allow",
        "nature"
    ],
    [
        "Plitvice Lakes National Park",
        "allow",
        "nature"
    ],
    [
        "Microscope",
        "allow",
        "object"
    ],
    [
        "Sextant",
        "allow",
        "object"
    ],
    [
        "Pocket watch",
        "allow",
        "object"
    ],
    [
        "Electric guitar",
        "allow",
        "object"
    ],
    [
        "Fountain pen",
        "allow",
        "object"
    ],
    [
        "The Fighting Temeraire",
        "allow",
        "illustration"
    ],
    [
        "Red Canna (paintings)",
        "allow",
        "illustration"
    ],
    [
        "Composition VIII",
        "allow",
        "illustration"
    ],
    [
        "Water Lilies (Monet series)",
        "allow",
        "illustration"
    ],
    [
        "Millau Viaduct",
        "allow",
        "complex-scene"
    ],
    [
        "Sister Sledge",
        "block",
        "group"
    ],
    [
        "En Vogue",
        "block",
        "group"
    ],
    [
        "Fifth Harmony",
        "block",
        "group"
    ],
    [
        "All Saints (group)",
        "block",
        "group"
    ],
    [
        "Danity Kane",
        "block",
        "group"
    ],
    [
        "The Ronettes",
        "block",
        "group"
    ],
    [
        "The Andrews Sisters",
        "block",
        "group"
    ],
    [
        "Heart (band)",
        "block",
        "group"
    ],
    [
        "Florence and the Machine",
        "block",
        "group"
    ],
    [
        "The Corrs",
        "block",
        "group"
    ],
    [
        "The Lacemaker (Vermeer)",
        "block",
        "illustration"
    ],
    [
        "Girl with a Red Hat",
        "block",
        "illustration"
    ],
    [
        "The Cradle (Morisot)",
        "block",
        "illustration"
    ],
    [
        "The Umbrellas (Renoir)",
        "block",
        "complex-illustration"
    ],
    [
        "The Kiss (Klimt)",
        "block",
        "illustration"
    ],
    [
        "Arnolfini Portrait",
        "block",
        "illustration"
    ],
    [
        "Whistler's Mother",
        "block",
        "illustration"
    ],
    [
        "Olympia (Manet)",
        "block",
        "illustration"
    ],
    [
        "Annunciation (Leonardo)",
        "block",
        "complex-illustration"
    ],
    [
        "Primavera (Botticelli)",
        "block",
        "complex-illustration"
    ]
]
if __name__ == "__main__":
    acquisition.main()
