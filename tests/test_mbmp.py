"""
Tests for the comparison of two passes. The squares are made up, with the levels of the real
squares of the first demo site read on 23 Dec 2026: band 11 near 4800, band 12 near 0.78 of
band 11, a spread of about 1.5 percent, and the hot pixel of 21 Sep 2025.
"""
import numpy
import pytest

from fluxara_check import mbmp

SIZE = 200
SITE = 100  # the site pixel of a square of 200, as cut_square cuts it


def ground(seed):
    """A clear square: band 11, band 12 and scene class 5 (not vegetated) everywhere."""
    rng = numpy.random.default_rng(seed)
    b11 = 4800 * (1 + 0.015 * rng.standard_normal((SIZE, SIZE)))
    b12 = 0.78 * b11 * (1 + 0.015 * rng.standard_normal((SIZE, SIZE)))
    return {"b11": b11, "b12": b12, "scl": numpy.full((SIZE, SIZE), 5, dtype="uint8")}


def with_patch(square, top, left, size=8, loss=0.10):
    """Band 12 loses this share of its light in a block, as methane would make it."""
    square["b12"][top:top + size, left:left + size] *= 1 - loss
    return square


def test_two_plain_passes_show_no_dark_patch():
    facts = mbmp.compare(ground(1), ground(2), SITE, SITE)
    assert facts["comparison"] == "no dark patch near the site"
    assert facts["kept_pct"] == 100.0
    assert facts["hot_pixels_target"] == facts["hot_pixels_reference"] == 0
    assert facts["hot_nearest_m"] is None
    assert 0.015 < facts["noise"] < 0.03
    assert facts["patch_pixels"] is None
    assert facts["bright_patch_pixels"] < 30
    assert facts["compare_problem"] is None
    assert facts["picture"].shape == (SIZE, SIZE)


def test_a_patch_at_the_site_is_found_with_its_size_strength_and_distance():
    facts = mbmp.compare(with_patch(ground(1), 98, 98), ground(2), SITE, SITE)
    assert facts["comparison"] == "dark patch near the site"
    assert 50 <= facts["patch_pixels"] <= 64
    assert -0.13 < facts["patch_strength"] < -0.08
    assert facts["patch_lowest"] < facts["patch_strength"]
    assert facts["patch_distance_m"] == 0


def test_a_patch_just_inside_500_m_counts_and_one_further_out_does_not():
    inside = mbmp.compare(with_patch(ground(1), 100, 124), ground(2), SITE, SITE)
    assert inside["comparison"] == "dark patch near the site"
    assert inside["patch_distance_m"] == 480
    outside = mbmp.compare(with_patch(ground(1), 100, 127), ground(2), SITE, SITE)
    assert outside["comparison"] == "no dark patch near the site"
    assert outside["dark_pixels"] >= 30


def test_a_patch_between_2_and_3_times_the_noise_counts():
    # The release of 7.18 t/h of 19 Oct 2021 lay mostly between 2 and 4 times the noise.
    target = with_patch(ground(1), 95, 95, size=10, loss=0.055)
    facts = mbmp.compare(target, ground(2), SITE, SITE)
    assert facts["comparison"] == "dark patch near the site"
    assert -3 * facts["noise"] < facts["patch_strength"] < -2 * facts["noise"]


def test_a_patch_smaller_than_30_pixels_does_not_count():
    facts = mbmp.compare(with_patch(ground(1), 98, 98, size=5, loss=0.2), ground(2), SITE, SITE)
    assert facts["comparison"] == "no dark patch near the site"
    assert facts["dark_pixels"] >= 25


def test_a_dark_patch_must_be_bigger_than_the_biggest_bright_patch_near_the_site():
    target = with_patch(ground(1), 98, 98)  # 64 dark pixels at the site
    target["b12"][110:120, 110:120] *= 1.1  # 100 bright pixels 280 m away, as changed ground can make
    facts = mbmp.compare(target, ground(2), SITE, SITE)
    assert facts["bright_patch_pixels"] >= 80
    assert facts["comparison"] == "no dark patch near the site"
    target["b12"][110:120, 110:120] /= 1.1
    target["b12"][110:115, 110:120] *= 1.1  # 50 bright pixels: now the dark patch is the bigger one
    assert mbmp.compare(target, ground(2), SITE, SITE)["comparison"] == "dark patch near the site"


def test_a_bright_field_far_from_the_site_does_not_hide_a_patch():
    # On 9 Oct 2021 changed fields 1 to 2 km from the stack made a bright patch of 2443 pixels.
    target = with_patch(ground(1), 98, 98)
    target["b12"][0:40, 0:60] *= 1.1
    facts = mbmp.compare(target, ground(2), SITE, SITE)
    assert facts["comparison"] == "dark patch near the site"
    assert facts["bright_patch_pixels"] < 30


def test_the_hot_spot_of_21_september_on_the_earlier_pass_is_left_out_and_counted():
    reference = ground(2)
    reference["b11"][108, 89], reference["b12"][108, 89] = 6638, 9580
    reference["b11"][109, 90], reference["b12"][109, 90] = 8000, 13487
    for row, col in ((107, 88), (108, 90), (110, 91), (112, 93)):  # warm pixels around the flame, up to 4 away
        reference["b11"][row, col] *= 1.3
        reference["b12"][row, col] *= 1.6
    facts = mbmp.compare(ground(1), reference, SITE, SITE)
    assert facts["hot_pixels_reference"] == 2
    assert facts["hot_pixels_target"] == 0
    assert facts["hot_nearest_m"] == round(((109 - SITE) ** 2 + (90 - SITE) ** 2) ** 0.5 * 20)  # the nearer of the two
    assert facts["comparison"] == "no dark patch near the site"
    assert numpy.isnan(facts["picture"][108, 89])
    assert numpy.isnan(facts["picture"][112, 93]) and numpy.isnan(facts["picture"][114, 95])
    assert not numpy.isnan(facts["picture"][115, 95])  # 6 pixels from the nearer hot pixel


def test_the_same_flame_would_have_looked_like_a_strong_patch_without_the_hot_spot_rule(monkeypatch):
    reference = ground(2)
    reference["b11"][97:103, 97:103] *= 1.38
    reference["b12"][97:103, 97:103] *= 2.6
    monkeypatch.setattr(mbmp, "HOT_FACTOR", 1000.0)
    monkeypatch.setattr(mbmp, "B11_SIGMAS", 1000.0)
    assert mbmp.compare(ground(1), reference, SITE, SITE)["moved_patch_pixels"] >= 30  # band 11 moved under it too
    monkeypatch.setattr(mbmp, "B11_PATCH_NOISES", 1000.0)
    facts = mbmp.compare(ground(1), reference, SITE, SITE)
    assert facts["comparison"] == "dark patch near the site"
    assert facts["patch_lowest"] < -0.4


def test_a_bright_roof_is_not_a_hot_spot():
    target = ground(1)
    target["b11"][100, 100], target["b12"][100, 100] = 12000, 8000  # twice as bright as the ground, but band 12 below band 11
    facts = mbmp.compare(target, ground(2), SITE, SITE)
    assert facts["hot_pixels_target"] == 0


def test_a_field_where_both_bands_changed_is_not_a_patch():
    target = ground(1)
    target["b11"][95:110, 95:110] *= 0.7
    target["b12"][95:110, 95:110] *= 0.6
    facts = mbmp.compare(target, ground(2), SITE, SITE)
    assert facts["comparison"] == "no dark patch near the site"


def test_cloud_over_a_patch_hides_it():
    target = with_patch(ground(1), 98, 98)
    target["scl"][90:110, 90:110] = 9
    facts = mbmp.compare(target, ground(2), SITE, SITE)
    assert facts["comparison"] == "no dark patch near the site"
    assert facts["kept_pct"] == 97.8  # the cloud of 20 by 20 pixels and 5 pixels around it: 30 by 30


@pytest.mark.parametrize("scene_class", [0, 1, 6, 11])
def test_every_class_that_is_not_ground_is_left_out(scene_class):
    reference = ground(2)
    reference["scl"][:, :10] = scene_class
    facts = mbmp.compare(ground(1), reference, SITE, SITE)
    assert facts["kept_pct"] == 95.0


@pytest.mark.parametrize("scene_class", [3, 8, 9, 10])
def test_cloud_and_shadow_are_left_out_with_100_m_around_them(scene_class):
    reference = ground(2)
    reference["scl"][:, :10] = scene_class
    facts = mbmp.compare(ground(1), reference, SITE, SITE)
    assert facts["kept_pct"] == 92.5  # 10 columns of cloud and 5 more


def test_pixels_without_data_are_left_out():
    target = ground(1)
    target["b12"][:20, :] = 0
    assert mbmp.compare(target, ground(2), SITE, SITE)["kept_pct"] == 90.0


def test_too_little_clear_ground_is_not_compared():
    reference = ground(2)
    reference["scl"][:101, :] = 6
    facts = mbmp.compare(ground(1), reference, SITE, SITE)
    assert facts["comparison"] == "not compared"
    assert facts["compare_problem"] == "only 49.5 percent of the square is clear ground in both passes"
    assert facts["noise"] is None
    assert numpy.isnan(facts["picture"]).all()


def test_exactly_half_clear_ground_is_compared():
    reference = ground(2)
    reference["scl"][:100, :] = 6
    assert mbmp.compare(ground(1), reference, SITE, SITE)["comparison"] == "no dark patch near the site"


def test_squares_of_different_sizes_are_refused():
    small = ground(2)
    small["scl"] = small["scl"][:100]
    with pytest.raises(ValueError, match="differ in size"):
        mbmp.compare(ground(1), small, SITE, SITE)


def test_the_fit_gives_the_factor_between_the_bands():
    b11 = numpy.array([[1000.0, 2000.0], [3000.0, 4000.0]])
    change, c = mbmp.single_pass(b11, 0.8 * b11, numpy.ones((2, 2), dtype=bool))
    assert c == pytest.approx(0.8)
    assert numpy.allclose(change, 0)


def test_the_fit_leaves_out_pixels_not_used():
    b11 = numpy.array([[1000.0, 2000.0], [3000.0, 4000.0]])
    b12 = 0.8 * b11
    b12[0, 0] = 99999
    used = numpy.array([[False, True], [True, True]])
    change, c = mbmp.single_pass(b11, b12, used)
    assert c == pytest.approx(0.8)
    assert numpy.isnan(change[0, 0])


def test_robust_noise_ignores_a_few_wild_values():
    values = numpy.concatenate([numpy.random.default_rng(3).standard_normal(10000) * 0.02, numpy.full(500, 5.0)])
    assert 0.019 < mbmp.robust_noise(values) < 0.023
    assert numpy.isnan(mbmp.robust_noise(numpy.array([])))


def test_grow_reaches_corners_and_stops_at_the_edge():
    mask = numpy.zeros((7, 7), dtype=bool)
    mask[0, 0] = mask[4, 4] = True
    grown = mbmp.grow(mask, 2)
    assert grown[2, 2] and grown[6, 6] and grown[2, 6] and grown[0, 2]
    assert not grown[0, 3] and not grown[3, 0] and not grown[6, 1]
    assert grown.sum() == 9 + 25 - 1


def test_patches_join_pixels_that_touch_by_a_corner():
    mask = numpy.zeros((5, 5), dtype=bool)
    mask[0, 0] = mask[1, 1] = mask[2, 2] = True
    mask[0, 4] = True
    groups = sorted(mbmp.patches(mask), key=len)
    assert [len(group) for group in groups] == [1, 3]
    assert sorted(groups[1]) == [(0, 0), (1, 1), (2, 2)]


def test_nearest_m_counts_pixels_of_20_m():
    assert mbmp.nearest_m([(103, 104), (100, 130)], 100, 100) == 100.0


def test_one_earlier_pass_as_a_dict_or_a_list_gives_the_same_facts():
    target = with_patch(ground(1), 98, 98)
    alone = mbmp.compare(target, ground(2), SITE, SITE)
    listed = mbmp.compare(target, [ground(2)], SITE, SITE)
    assert alone.pop("picture").tolist() == listed.pop("picture").tolist()
    assert alone.pop("patch_mask").tolist() == listed.pop("patch_mask").tolist()
    assert alone == listed
    assert alone["references"] == 1


def test_a_patch_is_found_against_the_middle_value_of_three_earlier_passes():
    facts = mbmp.compare(with_patch(ground(1), 98, 98), [ground(2), ground(3), ground(4)], SITE, SITE)
    assert facts["references"] == 3
    assert facts["comparison"] == "dark patch near the site"
    assert 50 <= facts["patch_pixels"] <= 64


def test_an_earlier_pass_with_a_plume_of_its_own_is_outvoted_by_the_other_two():
    # The real case of 29 Oct 2021: its newest earlier pass, 19 Oct, held the release of 7.18 t/h.
    plume_day = with_patch(ground(2), 98, 98)
    alone = mbmp.compare(ground(1), plume_day, SITE, SITE)
    assert alone["bright_patch_pixels"] >= 30  # the old plume shows as bright ground at the site
    three = mbmp.compare(ground(1), [plume_day, ground(3), ground(4)], SITE, SITE)
    assert three["bright_patch_pixels"] < 30
    assert three["comparison"] == "no dark patch near the site"


def test_a_hot_spot_on_any_earlier_pass_is_left_out_and_counted():
    flame = ground(3)
    flame["b11"][108, 89], flame["b12"][108, 89] = 6638, 9580
    facts = mbmp.compare(ground(1), [flame, ground(2), ground(4)], SITE, SITE)
    assert facts["hot_pixels_reference"] == 1
    assert numpy.isnan(facts["picture"][108, 89])


def test_cloud_on_any_earlier_pass_is_left_out():
    cloudy = ground(3)
    cloudy["scl"][90:110, 90:110] = 9
    facts = mbmp.compare(with_patch(ground(1), 98, 98), [cloudy, ground(2), ground(4)], SITE, SITE)
    assert facts["comparison"] == "no dark patch near the site"
    assert numpy.isnan(facts["picture"][100, 100])


def test_no_earlier_pass_or_earlier_passes_of_another_size_are_refused():
    with pytest.raises(ValueError, match="no earlier pass"):
        mbmp.compare(ground(1), [], SITE, SITE)
    small = {key: value[:100, :100] for key, value in ground(3).items()}
    with pytest.raises(ValueError, match="differ in size"):
        mbmp.compare(ground(1), [ground(2), small], SITE, SITE)


def test_a_dark_patch_where_band_11_moved_too_does_not_count():
    # The real case of 9 Oct 2022 at Casa Grande: band 11 under the patch moved by 1.43 times its noise.
    target = with_patch(ground(1), 98, 98)
    target["b11"][98:106, 98:106] *= 1.03  # 3 percent, about 1.4 times the noise of band 11 here
    target["b12"][98:106, 98:106] *= 1.03
    facts = mbmp.compare(target, ground(2), SITE, SITE)
    assert facts["comparison"] == "no dark patch near the site"
    assert facts["moved_patch_pixels"] >= 30
    assert facts["patch_b11_change"] is None


def test_a_dark_patch_where_band_11_stayed_counts_and_says_how_little_it_moved():
    # The release of 7.18 t/h of 19 Oct 2021: band 11 under it moved by 0.35 times its noise.
    target = with_patch(ground(1), 98, 98)
    target["b11"][98:106, 98:106] *= 1.007
    target["b12"][98:106, 98:106] *= 1.007
    facts = mbmp.compare(target, ground(2), SITE, SITE)
    assert facts["comparison"] == "dark patch near the site"
    assert 0 < facts["patch_b11_change"] < facts["b11_noise"]
    assert facts["moved_patch_pixels"] == 0


def test_a_patch_along_the_edge_of_a_shadow_on_an_earlier_pass_is_left_out():
    # The real case of 3 Nov 2022 at Casa Grande: a patch along the edge of a cloud shadow.
    target = with_patch(ground(1), 98, 98)
    shadow = ground(3)
    shadow["scl"][98:106, 106:130] = 3  # right next to the patch: the gap leaves 24 of its 64 pixels
    facts = mbmp.compare(target, [ground(2), shadow, ground(4)], SITE, SITE)
    assert facts["comparison"] == "no dark patch near the site"
    further = ground(3)
    further["scl"][98:106, 111:130] = 3  # 6 pixels to the east: the gap of 5 does not reach the patch
    assert mbmp.compare(target, [ground(2), further, ground(4)], SITE, SITE)["comparison"] == "dark patch near the site"


def test_clear_ground_leaves_out_other_classes_and_100_m_around_cloud():
    scl = numpy.full((40, 40), 5)
    scl[0, 0] = 6  # water: left out, nothing around it
    scl[20, 20] = 3  # shadow: left out with 5 pixels around it
    clear = mbmp.clear_ground(scl)
    assert not clear[0, 0] and clear[0, 1]
    assert not clear[20, 20] and not clear[25, 25] and clear[26, 20]
    assert int((~clear).sum()) == 1 + 11 * 11
