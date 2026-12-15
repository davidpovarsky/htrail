#!/usr/bin/env python3
"""Second frozen-source acquisition, declared after code freeze and before evaluation."""
from pathlib import Path
import prepare_independent_challenge as acquisition

# Model candidate was frozen at 85f343ba2dcb2f38af19b24ea87c6235a49383ce before
# these sources were acquired or evaluated. Labels remain provisional until
# assistant visual review; no filter inference is invoked by this module.
acquisition.ROOT = Path("/srv/pureline-poc/quality-20261128/independent-challenge-postfix")
acquisition.ID_PREFIX = "postfix"
acquisition.SEEDS = [
    [
        "Gemini 4",
        "allow",
        "space-scene"
    ],
    [
        "Apollo 15",
        "allow",
        "space-scene"
    ],
    [
        "Voyager 1",
        "allow",
        "object"
    ],
    [
        "Saturn V",
        "allow",
        "object"
    ],
    [
        "The Rolling Stones",
        "allow",
        "group"
    ],
    [
        "ZZ Top",
        "allow",
        "group"
    ],
    [
        "The Three Stooges",
        "allow",
        "group"
    ],
    [
        "The Who",
        "allow",
        "group"
    ],
    [
        "American bison",
        "allow",
        "nature"
    ],
    [
        "Red panda",
        "allow",
        "nature"
    ],
    [
        "Great Barrier Reef",
        "allow",
        "nature"
    ],
    [
        "Antelope Canyon",
        "allow",
        "nature"
    ],
    [
        "Saguaro",
        "allow",
        "nature"
    ],
    [
        "Violin",
        "allow",
        "object"
    ],
    [
        "Typewriter",
        "allow",
        "object"
    ],
    [
        "Bicycle",
        "allow",
        "object"
    ],
    [
        "Sailing ship",
        "allow",
        "complex-scene"
    ],
    [
        "Impression, Sunrise",
        "allow",
        "illustration"
    ],
    [
        "A Wheatfield with Cypresses",
        "allow",
        "illustration"
    ],
    [
        "The Treachery of Images",
        "allow",
        "illustration"
    ],
    [
        "TLC (group)",
        "block",
        "group"
    ],
    [
        "The Bangles",
        "block",
        "group"
    ],
    [
        "Girls Aloud",
        "block",
        "group"
    ],
    [
        "Sugababes",
        "block",
        "group"
    ],
    [
        "Bananarama",
        "block",
        "group"
    ],
    [
        "Wilson Phillips",
        "block",
        "group"
    ],
    [
        "Peter, Paul and Mary",
        "block",
        "group"
    ],
    [
        "The Carpenters",
        "block",
        "group"
    ],
    [
        "Eurythmics",
        "block",
        "group"
    ],
    [
        "2018 G20 Buenos Aires summit",
        "block",
        "complex-scene"
    ],
    [
        "The Milkmaid (Vermeer)",
        "block",
        "illustration"
    ],
    [
        "Woman with a Parasol – Madame Monet and Her Son",
        "block",
        "illustration"
    ],
    [
        "Lady with an Ermine",
        "block",
        "illustration"
    ],
    [
        "Portrait of Madame X",
        "block",
        "illustration"
    ],
    [
        "The Lady of Shalott (painting)",
        "block",
        "complex-illustration"
    ],
    [
        "Luncheon of the Boating Party",
        "block",
        "complex-illustration"
    ],
    [
        "Las Meninas",
        "block",
        "complex-illustration"
    ],
    [
        "The Gleaners",
        "block",
        "complex-illustration"
    ],
    [
        "Liberty Leading the People",
        "block",
        "complex-illustration"
    ],
    [
        "Berthe Morisot with a Bouquet of Violets",
        "block",
        "illustration"
    ]
]
if __name__ == "__main__":
    acquisition.main()
