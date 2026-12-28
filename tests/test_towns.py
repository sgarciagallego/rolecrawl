"""The lists of towns, and which of them a job's location names."""

from __future__ import annotations

import time
import unittest
from collections import Counter

from rolecrawl import files, gate, places, towns

COLUMNS = 7
CORNERS = {"GB": (49, 61, -9, 2), "US": (18, 72, -180, -66), "AU": (-44, -9, 96, 168), "DE": (47, 56, 5, 16)}


def reach(country: str, commutable: list[str], distance: str) -> towns.Reach:
    found = towns.reach({"country": country, "commutable": commutable, "commute_distance": distance})
    assert found is not None
    return found


class Lists(unittest.TestCase):
    def test_each_country_has_one_that_credits_geonames(self) -> None:
        for name, entry in places.COUNTRIES.items():
            with self.subTest(name):
                text = (files.SHIPPED / towns.file(entry["code"])).read_text(encoding="utf-8")
                self.assertTrue(text.startswith("\n".join(towns.HEAD) + "\n"))
                self.assertIn("geonames.org", text.lower())
                self.assertIn("creativecommons.org/licenses/by/4.0", text)
                self.assertTrue(all(3 < row.count("\t") < COLUMNS for row in text.splitlines() if row[0] != "#"))

    def test_every_town_can_be_placed(self) -> None:
        for name, entry in places.COUNTRIES.items():
            with self.subTest(name):
                found = towns.of(entry["code"])
                assert found is not None
                states = set(places.STATE_NAMES.get(name, {}))
                self.assertEqual({t.state for t in found.towns if t.name != "Dhekelia"}, states or {""})
                south, north, west, east = CORNERS.get(entry["code"], (-90, 90, -180, 180))
                outside = [t.name for t in found.towns if not (south < t.north < north and west < t.east < east)]
                self.assertLessEqual({*outside}, {"Dhekelia"})  # a British base in Cyprus

    def test_the_largest_towns_of_a_country_are_all_there(self) -> None:
        for name, entry in places.COUNTRIES.items():
            found = towns.of(entry["code"])
            assert found is not None
            states = {towns.alike(s) for s in [*places.STATES.get(name, []), *places.PARTS, *places.NO_TOWN]}
            cities = [p for p in entry["places"] if not places.area(p)[1] and towns.alike(p) not in states]
            with self.subTest(name):
                self.assertEqual([p for p in cities if towns.alike(p) not in found.named], [])

    def test_each_code_of_a_state_has_its_own_name(self) -> None:
        for country, codes in places.STATE_CODES.items():
            named = places.STATE_NAMES[country]
            with self.subTest(country):
                self.assertEqual(sorted(named), sorted(codes))
                missing = {towns.alike(s) for s in places.STATES[country]} - {towns.alike(s) for s in named.values()}
                self.assertLessEqual(missing, {"new england"})  # which is several states
                for code, name in named.items():  # each letter of the code is in the name, in that order
                    letters = iter(f"{name} Territory".upper())  # YT was the Yukon Territory
                    self.assertTrue(all(letter in letters for letter in code), (code, name))
        us = places.STATE_NAMES["United States"]
        self.assertEqual(
            [us[c] for c in ("TX", "NJ", "OR", "ME", "MA")], ["Texas", "New Jersey", "Oregon", "Maine", "Massachusetts"]
        )


class Distances(unittest.TestCase):
    def test_miles_and_kilometres_are_read_as_people_write_them(self) -> None:
        for said, km in (
            *(("10 miles", 16.09), ("1 mile", 1.61), ("5mi", 8.05), ("10 Miles", 16.09), (" 20 km ", 20)),
            *(("7,5 km", 7.5), ("2.5 km", 2.5), ("20 kilometres", 20), ("20 kilometers", 20), ("20kms", 20)),
        ):
            with self.subTest(said):
                self.assertAlmostEqual(towns.km(said), km, 2)
        for said in ("", "10", "ten miles", "0 km", "-5 km", "10 metres", "10 miles or so", "10 min", "miles"):
            with self.subTest(said):
                self.assertEqual(towns.km(said), 0)

    def test_a_distance_is_in_a_straight_line(self) -> None:
        uk = towns.of("GB")
        assert uk is not None
        leeds, york, london = (uk.named[name][0] for name in ("leeds", "york", "london"))
        self.assertAlmostEqual(towns.apart(leeds, york), 35, delta=2)
        self.assertAlmostEqual(towns.apart(leeds, london), 273, delta=5)
        self.assertEqual(towns.apart(leeds, leeds), 0)

    def test_the_ai_is_told_how_far_in_your_own_unit(self) -> None:
        miles, km = reach("United Kingdom", ["Leeds"], "10 miles"), reach("Germany", ["Köln"], "50 km")
        self.assertEqual(miles.how_far("Guiseley (Hybrid)", "10 miles"), "Guiseley is 9 miles from Leeds")
        self.assertEqual(km.how_far("Düsseldorf", "50 km"), "Düsseldorf is 34 km from Köln")
        self.assertEqual(miles.how_far("Wakefield; Guiseley", "10 miles"), "Wakefield is 8 miles from Leeds")  # nearest
        for nothing in ("Leeds", "York", "Bradford; Leeds", ""):
            with self.subTest(nothing):
                self.assertEqual(miles.how_far(nothing, "10 miles"), "")


class Reading(unittest.TestCase):
    """Most of these are locations of real adverts, or have their form."""

    def check(self, country: str, middle: str, distance: str, within: tuple[str, ...], beyond: tuple[str, ...]) -> None:
        r = reach(country, [middle], distance)
        self.assertEqual([loc for loc in within if not r.named(loc)], [], "missed")
        self.assertEqual([loc for loc in beyond if r.named(loc)], [], "taken")

    def test_a_town_nearby_counts_in_every_form_that_job_boards_have(self) -> None:
        near = (
            *("Bradford", "Bradford, UK", "Hybrid - Bradford", "Bradford (Hybrid)", "BRADFORD", "Bradford Office"),
            *(
                "London; Bradford",
                "London / Bradford",
                "London or Bradford",
                "London and Bradford",
                "London, UK, Bradford",
            ),
            *("UK - Bradford", "GB-Bradford-City Park", "['London', 'Bradford']", "Bradford, West Yorkshire, England"),
        )
        far = ("York", "Hull, UK", "Manchester", "London", "Remote", "United Kingdom", "Leedstown", "")
        self.check("United Kingdom", "Leeds", "10 miles", near, far)

    def test_a_longer_name_is_another_place(self) -> None:
        self.check("United Kingdom", "Leeds", "10 miles", (), ("Bradford on Avon", "Bradford-on-Avon, UK"))
        self.check("United States", "Boston", "25 miles", ("Cambridge, MA",), ("Brighton Beach, NY",))

    def test_a_state_or_a_country_says_which_town_it_is(self) -> None:
        self.check(
            "United Kingdom", "Peterborough", "50 miles", ("Boston", "Boston, UK"), ("Boston, MA", "US-MA-Boston")
        )
        near = ("Medford, MA", "Medford, Massachusetts", "US-MA-Medford", "US - Medford, MA, United States", "Medford")
        far = (
            "Medford, OR",
            "Medford, Oregon",
            "US-OR-Medford",
            "Medford Office, OR",
            "Bellevue, Washington, United States",
        )
        self.check("United States", "Boston", "25 miles", near, far)
        self.check("United States", "New York", "50 miles", ("Newark, New Jersey", "Newark, NJ"), ("Newark, DE",))
        self.check("Australia", "Perth", "50 km", ("Fremantle WA", "Fremantle, Western Australia"), ("Fremantle, NSW",))

    def test_the_job_board_says_which_town_it_is_when_the_location_does_not(self) -> None:
        for country, middle, loc, based, within in (
            ("United Kingdom", "Peterborough", "Boston", "United States", False),
            ("United Kingdom", "Peterborough", "Boston", "Boston, Massachusetts, United States", False),
            ("United Kingdom", "Peterborough", "Boston", "United Kingdom", True),
            (
                "United Kingdom",
                "Peterborough",
                "Boston",
                "London, England, United Kingdom; New York, United States",
                True,
            ),
            ("United Kingdom", "Peterborough", "Boston", "Engineering", True),  # Lever has the department there
            ("United Kingdom", "Peterborough", "Boston, UK", "United States", True),  # its own words come first
            ("United Kingdom", "Peterborough", "York", "Boston, UK", False),  # an office is not where the job is
            ("United Kingdom", "Derby", "Melbourne", "United Kingdom", True),
            ("United Kingdom", "Derby", "Melbourne", "Australia", False),
            ("United States", "Boston", "Medford", "Medford, Oregon, United States", False),
            ("United States", "Boston", "Medford", "United States", True),
            ("United States", "New York", "Florida", "United States", False),
            ("Switzerland", "Martigny", "Fully remote", "Switzerland", False),
        ):
            with self.subTest(near=middle, loc=loc, based=based):
                self.assertEqual(bool(reach(country, [middle], "50 miles").named(loc, based)), within)

    def test_a_state_that_is_a_town_too_can_be_either(self) -> None:
        near = ("Boston, New York", "New York, Boston", "Seattle, Washington; Boston", "New York City, NY, Boston, MA")
        self.check("United States", "Boston", "25 miles", near, ("Buffalo, New York", "New York, New York"))
        self.check("United States", "Buffalo", "10 miles", ("Buffalo, New York", "Buffalo, NY"), ("New York",))

    def test_the_name_of_a_state_or_a_region_is_not_a_village(self) -> None:
        far = ("Florida", "Florida, United States", "Jacksonville - Florida - United States")
        self.check("United States", "New York", "60 miles", ("Florida, NY",), far)
        self.check("Netherlands", "Venlo", "50 km", (), ("Remote, North America", "Remote in Latin America"))

    def test_a_name_that_means_a_far_larger_place_needs_its_own_country_or_area(self) -> None:
        near = ("Melbourne, UK", "Melbourne, Derbyshire", "Melbourne, England")
        self.check("United Kingdom", "Derby", "10 miles", near, ("Melbourne", "Melbourne, Australia", "Melbourne, VIC"))
        self.check("United States", "Columbus", "40 miles", ("London, OH",), ("London", "London, UK", "London, KY"))

    def test_a_name_that_is_a_word_too_needs_its_state_or_country_straight_after_it(self) -> None:
        words = ("Fully remote", "Fully remote, Switzerland", "Remote (fully)", "Fully")
        self.check("Switzerland", "Martigny", "20 km", ("Fully, Switzerland", "Fully, CH"), words)
        words = ("US - Central", "Central", "Central Los Angeles", "Downtown Seattle, WA")
        self.check("United States", "Baton Rouge", "20 miles", ("Central, LA", "Central, Louisiana"), words)

    def test_every_name_that_a_location_uses_as_a_word_is_known_as_one(self) -> None:
        for entry in places.COUNTRIES.values():
            found = towns.of(entry["code"])
            assert found is not None
            as_words = {key for key in found.named if not gate.NOT_A_PLACE.sub(" ", key).strip()}
            with self.subTest(entry["code"]):
                self.assertLessEqual(as_words, towns.WORDS)

    def test_you_can_live_in_a_town_whose_name_is_a_word(self) -> None:
        for country, name in (
            ("Switzerland", "Fully"),
            ("United States", "Home, WA"),
            ("United States", "Central, LA"),
        ):
            with self.subTest(name):
                r = reach(country, [name], "20 km")
                self.assertEqual(r.unknown, [])
                self.assertGreater(len(r.towns), 1)

    def test_other_names_and_spellings_are_the_same_town(self) -> None:
        near = ("Cologne", "Köln", "Koeln", "KÖLN", "Düsseldorf", "Dusseldorf", "Duesseldorf", "Leverkusen, DE")
        self.check("Germany", "Cologne", "50 km", near, ("Berlin", "München"))
        self.check(
            "United States", "Minneapolis", "20 miles", ("St. Paul, MN", "Saint Paul, Minnesota"), ("St. Louis, MO",)
        )
        self.check("United Kingdom", "Cambridge", "50 miles", ("King's Lynn", "Kings Lynn", "King\u2019s Lynn"), ())

    def test_a_smaller_town_has_the_short_name_that_people_write(self) -> None:
        self.check("Germany", "Bonn", "20 km", ("Hennef", "Hennef (Sieg)", "Hennef, Deutschland"), ())
        self.check("United Kingdom", "Hastings", "10 miles", ("Bexhill", "Bexhill-on-Sea", "Bexhill on Sea, UK"), ())

    def test_or_is_a_word_and_oregon_only_in_capitals(self) -> None:
        self.check(
            "United States", "Portland, OR", "25 miles", ("Beaverton, OR", "Seattle or Beaverton"), ("Portland, ME",)
        )

    def test_a_very_long_location_takes_no_time(self) -> None:
        r = reach("United Kingdom", ["Leeds"], "10 miles")
        for word in ("Bradford ", "UK, ", "Newport, ", "St. ", "a-"):
            start = time.perf_counter()
            r.named(word * 50_000)
            with self.subTest(word):
                self.assertLess(time.perf_counter() - start, 1)


class WhatReadersFound(unittest.TestCase):
    """Locations that an independent reading showed to be taken for the wrong place, or missed."""

    def test_a_town_in_reach_is_not_missed(self) -> None:
        for country, middle, distance, loc, based in (
            ("United Kingdom", "Newcastle", "15 miles", "Gateshead (Hybrid)", ""),
            ("United Kingdom", "Durham", "20 miles", "Newcastle (Hybrid)", ""),
            ("United Kingdom", "Leeds", "10 miles", "Bradford (ON-SITE)", ""),
            ("United Kingdom", "Leeds", "10 miles", "BRADFORD - IN OFFICE", ""),
            ("United Kingdom", "Leeds", "10 miles", "Guiseley (Hybrid)", "San Francisco, California, United States"),
            ("United Kingdom", "St Albans", "25 miles", "London Victoria", ""),
            ("United Kingdom", "Dundee", "20 miles", "Perth, Perth and Kinross, United Kingdom", ""),
            ("United Kingdom", "Dundee", "25 miles", "Blairgowrie and Rattray", ""),
            ("United Kingdom", "St Albans", "25 miles", "London, Dublin, Ireland (hybrid)", "United Kingdom"),
            ("United Kingdom", "St Albans", "25 miles", "London, Dublin, Ireland (hybrid)", ""),
            ("United Kingdom", "St Albans", "25 miles", "London, Austin, TX", ""),
            ("United Kingdom", "St Albans", "25 miles", "LONDON VICTORIA", ""),
            ("United Kingdom", "St Albans", "25 miles", "London Victoria, UK", ""),
            ("United Kingdom", "St Albans", "25 miles", "London, New York, NY", ""),
            ("United Kingdom", "St Albans", "25 miles", "London, Washington, DC", ""),
            ("United Kingdom", "St Albans", "25 miles", "London, Singapore, Hong Kong", ""),
            ("United Kingdom", "Livingston", "25 miles", "Edinburgh, England, United Kingdom", ""),
            ("United States", "Worcester, MA", "50 miles", "Boston, New York, Washington, DC", ""),
            ("United States", "Worcester, MA", "50 miles", "Boston OR United States", ""),
            ("United States", "Sugar Land", "25 miles", "Houston, MD Anderson Cancer Center", ""),
            ("Switzerland", "Winterthur", "25 km", "Zürich, AI Lab", ""),
            ("United States", "Portland, OR", "20 miles", "Beaverton, Washington County, OR", ""),
            ("United Kingdom", "Leeds", "10 miles", "Bradford, Munich, Germany", ""),
            ("United Kingdom", "Leeds", "10 miles", "Bradford, Remote, Germany", ""),
            ("United States", "Atlanta", "40 miles", "Dallas, GA USA", ""),
            ("United States", "Atlanta", "40 miles", "Dallas, GA Hybrid", "United States"),
            ("United States", "Atlanta", "40 miles", "Dallas, GA United States", ""),
            ("United States", "Worcester, MA", "50 miles", "BOSTON, NEW YORK, NY", ""),
            ("United States", "Newark, NJ", "20 miles", "NEW YORK (HYBRID)", ""),
            ("United States", "Newark, NJ", "20 miles", "New York (Hybrid)", ""),
            ("United States", "St. Louis, MO", "20 miles", "Town and Country, MO", ""),
            ("Germany", "Leipzig", "40 km", "Halle", ""),
            ("Germany", "Leipzig", "40 km", "Halle (Saale)", ""),
            ("Germany", "Heidelberg", "25 km", "St. Leon-Rot", ""),
            ("India", "Chennai", "30 km", "Tambaram, TN, IN", ""),
            ("Spain", "Madrid", "30 km", "Getafe, MD, Spain", ""),
            ("Spain", "Madrid", "30 km", "Getafe, MD", "Spain"),
            ("Spain", "Bilbao", "60 km", "Mondrag\u00f3n", ""),
            ("Netherlands", "Amsterdam", "25 km", "Haarlem, NH, Netherlands", ""),
            ("Switzerland", "St. Gallen", "30 km", "Wil SG", ""),
            ("Switzerland", "Bern", "40 km", "Murten", ""),
            ("Switzerland", "Bern", "40 km", "Morat", ""),
            ("Ireland", "Dublin", "40 km", "NAAS, CO KILDARE", ""),
            ("France", "Paris", "20 km", "COURBEVOIE - LA DEFENSE", ""),
            ("Canada", "Vancouver", "30 km", "Burnaby, Victoria, BC", ""),
            ("United States", "Worcester, MA", "50 miles", "Boston, New York, NY", ""),
            ("United States", "Honolulu", "30 miles", "Aiea, HI", ""),
            ("United Kingdom", "St Albans", "25 miles", "London, New York, USA", ""),
            ("United States", "Oakland, CA", "15 miles", "San Francisco, New York, United States", ""),
            ("United States", "Newark, NJ", "20 miles", "New York, Orange County, CA", ""),
            ("United States", "Indianapolis", "30 miles", "Lebanon IN USA", ""),
            ("United States", "Indianapolis", "30 miles", "Lebanon IN USA", "United States"),
            ("United States", "Arlington, VA", "10 miles", "Washington, D.C.", ""),
            ("United States", "Arlington, VA", "10 miles", "Washington D.C., United States", ""),
            ("Switzerland", "Basel", "10 km", "Reinach, Basel-Landschaft, Switzerland", ""),
            ("United Kingdom", "Durham", "20 miles", "Newcastle, County Durham", ""),
            ("United States", "Honolulu", "30 miles", "Ewa Beach, HI", ""),
        ):
            with self.subTest(near=middle, loc=loc, based=based):
                self.assertTrue(reach(country, [middle], distance).named(loc, based))

    def test_a_town_far_away_is_not_taken(self) -> None:
        for country, middle, distance, loc, based in (
            ("United Kingdom", "Cambridge", "10 miles", "Cambridge, MA", ""),
            ("United Kingdom", "Cambridge", "10 miles", "Cambridge MA 02139", ""),
            ("United Kingdom", "Cambridge", "10 miles", "Cambridge, MA", "United States"),
            ("Canada", "Victoria, BC", "10 km", "Melbourne, Victoria", ""),
            ("Switzerland", "Buchs, SG", "10 km", "Buchs AG", ""),
            ("United States", "Boston", "10 miles", "Medford, OR USA", ""),
            ("United States", "Brunswick, ME", "30 miles", "Portland, Multnomah County, OR", ""),
            ("United Kingdom", "Peterborough", "50 miles", "Boston, Suffolk County, MA", ""),
            ("United States", "Omaha", "20 miles", "Bellevue, Washington, United States", ""),
            ("United States", "Atlanta", "40 miles", "Dallas, TX Hybrid", ""),
            ("United Kingdom", "Bangor, Wales", "10 miles", "Bangor, Northern Ireland", ""),
            ("United Kingdom", "Durham", "20 miles", "Newcastle, County Down, Northern Ireland", ""),
            ("United Kingdom", "Durham", "20 miles", "Newcastle, Co. Down, Northern Ireland", ""),
            ("United Kingdom", "Manchester", "10 miles", "Manchester, New York, USA", ""),
            ("United States", "Peoria, IL", "15 miles", "Washington, D.C.", ""),
            ("United States", "Baltimore", "20 miles", "Washington, District of Columbia, United States", ""),
            ("Switzerland", "Basel", "10 km", "Reinach, Aargau, Switzerland", ""),
            ("Netherlands", "Amsterdam", "25 km", "Haarlem, NY", ""),
            ("United States", "Vancouver, WA", "20 miles", "Vancouver, BC (Remote)", "United States"),
            ("United States", "Vancouver, WA", "20 miles", "Vancouver, BC, Canada", "United States"),
            ("Spain", "Madrid", "30 km", "Getafe, MD, United States", "Spain"),
            ("United States", "Boston", "10 miles", "Boston, Lincolnshire, UK", "Boston, Lincolnshire, UK"),
            ("United States", "Buffalo", "25 miles", "Hamburg, Hamburg, Germany", "Hamburg, Hamburg, Germany"),
        ):
            with self.subTest(near=middle, loc=loc, based=based):
                self.assertEqual(reach(country, [middle], distance).named(loc, based), [])

    def test_a_name_of_yours_means_the_place_that_you_would_mean(self) -> None:
        for country, name, north in (
            ("United Kingdom", "Newcastle", 54.97),
            ("United Kingdom", "Stockton", 54.57),
            ("United Kingdom", "Newport (Telford and Wrekin)", 52.77),
            ("United Kingdom", "Greater Manchester", 53.48),
            ("Spain", "Salamanca", 40.97),
            ("Germany", "Halle (Saale)", 51.48),
            ("Germany", "Frankfurt (Oder)", 52.35),
            ("Switzerland", "Buchs AG", 47.39),
            ("United States", "Downtown Seattle", 47.61),
            ("United States", "new york", 40.71),
            ("United States", "Washington, D.C.", 38.90),
            ("United Kingdom", "Leeds city centre", 53.80),
            ("United Kingdom", "Bangor, Wales", 53.23),
            ("United Kingdom", "Bangor, North Wales", 53.23),
            ("United States", "Bloomington, Central Illinois", 40.48),
            ("United Kingdom", "Edinburgh, England", 55.95),
            ("United Kingdom", "Newcastle, Northern Ireland", 54.22),
            ("United Kingdom", "Newport Isle of Wight", 50.70),
        ):
            with self.subTest(name):
                (found,) = reach(country, [name], "1 mile").middles(name)
                self.assertAlmostEqual(found.north, north, delta=0.02)

    def test_a_name_that_is_not_understood_whole_is_reported_and_never_measured_from(self) -> None:
        for country, name in (
            ("United Kingdom", "Wales"),
            ("United Kingdom", "Wales, UK"),
            ("United Kingdom", "Newport, Shropshire"),
            ("United Kingdom", "Newport Shropshire"),
            ("United States", "California, USA"),
            ("United States", "Bay Area"),
            ("United States", "California"),
            ("United States", "Northern Virginia"),
            ("United States", "SF Bay Area"),
        ):
            with self.subTest(name):
                self.assertEqual(reach(country, [name], "1 mile").unknown, [name])

    def test_the_other_towns_of_a_name_are_written_as_the_map_has_them(self) -> None:
        r = reach("United Kingdom", ["Newport, Shropshire"], "1 mile")
        self.assertEqual(
            r.like("Newport, Shropshire")[:3], ["Newport", "Newport (Isle of Wight)", "Newport (Telford and Wrekin)"]
        )
        self.assertEqual(r.like("Leeds, Shropshire"), [])

    def test_every_town_is_found_by_the_name_it_has(self) -> None:
        for name in places.COUNTRIES:
            r = reach(name, [], "1 km")
            assert r.map is not None
            with_a_word = [t for t in r.map.towns if towns.NEXT_PLACE.search(t.name)]
            some = r.map.towns[:300] + r.map.towns[300::20] + with_a_word
            missed = [t.name for t in some if not any(t in s.towns for p in r.parts(t.name) for s in r.read(p))]
            with self.subTest(name):
                self.assertEqual(missed, [])

    def test_a_watcher_takes_up_a_changed_list_of_places(self) -> None:
        cfg = {"country": "United Kingdom", "commutable": ["Leeds"], "commute_distance": "10 miles"}
        before = towns.reach(cfg)
        self.assertIs(towns.reach(cfg), before)
        towns.forget()
        self.assertIsNot(towns.reach(cfg), before)

    def test_many_places_from_a_stranger_take_no_time(self) -> None:
        uk = reach("United Kingdom", ["Peterborough"], "50 miles")
        us = reach("United States", ["Newark, NJ"], "20 miles")
        for r, loc, based in (
            *((uk, "Boston; ", "Boston, "), (uk, "Boston, ", "Boston; "), (uk, "Ely, ", "Ely, ")),
            *((uk, "Ely, Zz, ", "Ely, Zz, "), (uk, "Perth and Kinross, ", "Perth and Kinross, ")),
            *((us, "New York, ", "New York, "), (us, "Newark, Essex County, ", ""), (us, "Newark ", "Newark ")),
        ):
            with self.subTest(loc, based=based):
                start = time.perf_counter()
                r.named(loc * 5_000, based * 5_000)
                self.assertLess(time.perf_counter() - start, 1)  # under 0.1 on its own, and CI is slower


class Middle(unittest.TestCase):
    """The town that each name in `commutable` means."""

    def middles(self, country: str, *names: str) -> tuple[list[tuple[str, str]], list[str]]:
        r = reach(country, [*names], "1 mile")
        by_area = country == "United Kingdom"  # whose nations are in no address
        return sorted({(m.name, m.area if by_area else m.state) for _, m in r.towns.values()}), r.unknown

    def test_it_is_the_largest_unless_its_area_or_state_is_given(self) -> None:
        for name, area in (
            *(("Newport", ""), ("Newport, Wales", ""), ("Newport (Isle of Wight)", "Isle of Wight")),
            *(("Newport, Isle of Wight", "Isle of Wight"), ("Newport, UK", "")),
        ):
            with self.subTest(name):
                self.assertEqual(self.middles("United Kingdom", name), ([("Newport", area)], []))
        for name, state in (
            ("Portland", "OR"),
            ("Portland, OR", "OR"),
            ("Portland, Maine", "ME"),
            ("Portland ME", "ME"),
        ):
            with self.subTest(name):
                self.assertEqual(self.middles("United States", name), ([("Portland", state)], []))

    def test_words_around_a_name_leave_it_the_same_town(self) -> None:
        for name in ("Leeds, West Yorkshire", "Central Leeds", "leeds", "Leeds UK"):
            with self.subTest(name):
                self.assertEqual(self.middles("United Kingdom", name), ([("Leeds", "")], []))
        self.assertEqual(self.middles("United Kingdom", "Leeds or York")[0], [("Leeds", ""), ("York", "")])

    def test_a_name_on_no_map_is_reported_and_the_others_still_count(self) -> None:
        found, unknown = self.middles("United Kingdom", "Leeds", "Little Snoring", "York or Little Snoring")
        self.assertEqual((found, unknown), ([("Leeds", ""), ("York", "")], ["Little Snoring"]))

    def test_nothing_is_added_without_a_distance_or_a_map(self) -> None:
        cfg = {"country": "United Kingdom", "commutable": ["Leeds"]}
        for more in ({}, {"commute_distance": ""}, {"commute_distance": "10 miles", "country": "Norway"}):
            with self.subTest(more):
                self.assertIsNone(towns.reach(cfg | more))
        self.assertIsNone(towns.themselves({"country": "Norway", "commutable": ["Oslo"]}))
        self.assertIsNone(towns.themselves({"country": "United Kingdom", "commutable": []}))

    def test_most_names_are_used_once_so_a_town_can_be_picked_by_name(self) -> None:
        for entry in places.COUNTRIES.values():
            found = towns.of(entry["code"])
            assert found is not None
            same = Counter((towns.alike(t.name), t.state, t.area) for t in found.towns)
            with self.subTest(entry["code"]):
                self.assertLess(sum(n - 1 for n in same.values()), len(found.towns) / 50)
