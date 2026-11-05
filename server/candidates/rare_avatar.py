import json
import logging
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from ..data_store import ROOT
from ..effects import normalize_enchant_status
from ..neople_client import clean_text, get_item_icon_url
from ..repositories.auction_repository import get_lowest_auction_item_by_exact_name
from ..repositories.item_repository import fetch_item_details, fetch_set_item_detail, search_items_by_name

STAT_KEYS = {"힘": "str", "지능": "int", "체력": "vit", "정신력": "spr"}


@lru_cache(maxsize=1)
def load_rare_avatar_db():
    with (ROOT / "Docs/rare_avatar_db.json").open(encoding="utf-8") as handle:
        return json.load(handle)


def get_monthly_rare_avatar_box_names(now=None):
    now = now or datetime.now(timezone(timedelta(hours=9)))
    previous = now.month - 1 or 12
    return [
        f"[{month}월]{space}클론 레어 아바타{suffix} 풀세트 상자"
        for month in (now.month, previous)
        for suffix in ("", "(교환불가)")
        for space in ("", " ")
    ] + [
        "클론 레어 아바타 풀세트 상자",
        "클론 레어 아바타(교환불가) 풀세트 상자",
    ]


def find_rare_avatar_box(now=None):
    items = []
    for name in get_monthly_rare_avatar_box_names(now):
        try:
            items.append(get_lowest_auction_item_by_exact_name(name))
        except Exception:
            logging.warning("클레압 상자 가격 조회 실패: %s", name)
    # Monthly boxes expire; a preserved price does not prove the box can still be bought.
    priced = [
        item for item in items
        if item.get("itemId")
        and isinstance((item.get("auction") or {}).get("minUnitPrice"), (int, float))
        and item["auction"]["minUnitPrice"] > 0
        and not item.get("isLastKnownPrice")
        and not item["auction"].get("isLastKnownPrice")
    ]
    return min(priced, key=lambda item: item["auction"]["minUnitPrice"], default={})


def get_avatar_option_stat(row, stat_name):
    match = re.search(rf"{re.escape(stat_name)}\s*\+?\s*(\d+(?:\.\d+)?)\s*증가", clean_text(row.get("optionAbility")))
    return float(match.group(1)) if match else 0


def get_avatar_body_stat(rows, details, stat_name):
    def stat_value(status):
        effects = normalize_enchant_status(status)
        return float(effects.get(STAT_KEYS[stat_name]) or 0) + float(effects.get("allStat") or 0)

    total = sum(get_avatar_option_stat(row, stat_name) for row in rows)
    sets = {}
    for row in rows:
        detail = details.get(row.get("itemId")) or row
        total += stat_value(detail.get("itemStatus") or [])
        set_id = detail.get("setItemId")
        if set_id:
            sets.setdefault(set_id, set()).add(row.get("slotId"))
    for set_id, slots in sets.items():
        detail = fetch_set_item_detail(set_id)
        if not detail.get("setItemOption"):
            raise ValueError(f"아바타 세트 상세 누락: {set_id}")
        for option in detail["setItemOption"]:
            if int(option.get("setEquipCount") or 0) <= len(slots):
                total += stat_value(option.get("status") or [])
    return total


def build_rare_avatar_set_candidate(payload, stat_name, top_option, buffer_baseline=None, switching_rows=None, emblem_stat=None, skill_bonuses=None, skill_contributions=None):
    db = load_rare_avatar_db()
    rows = [row for row in payload.get("avatar") or [] if row.get("slotId") not in {"WEAPON", "AURORA"}]
    by_slot = {row.get("slotId"): row for row in rows}
    missing = [slot for slot in db["slots"] if (by_slot.get(slot["slotId"]) or {}).get("itemRarity") != "레어"]
    if not missing:
        return None
    box = find_rare_avatar_box()
    if not box:
        return None
    switching_rows = [row for row in switching_rows or [] if row.get("slotId") in {"JACKET", "PANTS"}]
    item_ids = [row["itemId"] for row in rows + switching_rows if row.get("itemId")]
    details = {row["itemId"]: row for row in fetch_item_details(item_ids)}
    if any(item_id not in details for item_id in item_ids):
        logging.warning("클레압 추천 제외: 현재 아바타 상세 누락")
        return None
    target_slots = []
    for slot in missing:
        item = next((
            item for item in search_items_by_name(slot["itemName"], word_type="match")
            if item.get("itemName") == slot["itemName"]
            and any(job.get("jobId") == payload.get("jobId") for job in item.get("jobs") or [])
        ), None)
        if not item:
            logging.warning("클레압 추천 제외: 직업별 대상 아바타 누락 (%s)", slot["slotId"])
            return None
        current = by_slot.get(slot["slotId"]) or {}
        option = f"{stat_name} {slot['options'][stat_name]} 증가" if stat_name in slot["options"] else slot["defaultOption"]
        if slot["slotId"] == "JACKET":
            option = clean_text(current.get("optionAbility")) or (f"{top_option} 스킬Lv +1" if top_option else "")
        target = {**item, "slotId": slot["slotId"], "slotName": slot["slotName"], "itemRarity": "레어", "optionAbility": option, "emblems": [], "platinumEmblems": [], "iconUrl": get_item_icon_url(item["itemId"])}
        details[item["itemId"]] = {**item, "setItemId": db["setItemId"]}
        target_slots.append(target)
    targets = {row["slotId"]: row for row in target_slots}
    target_rows = [targets.get(row["slotId"], row) for row in rows]
    target_rows.extend(row for row in target_slots if row["slotId"] not in by_slot)
    try:
        current_stat = get_avatar_body_stat(rows, details, stat_name)
        target_stat = get_avatar_body_stat(target_rows, details, stat_name)
        switching_by_slot = {row["slotId"]: row for row in switching_rows}
        buff_rows = list({**by_slot, **switching_by_slot}.values())
        buff_target_rows = list({**{row["slotId"]: row for row in target_rows}, **switching_by_slot}.values())
        buff_stat_delta = get_avatar_body_stat(buff_target_rows, details, stat_name) - get_avatar_body_stat(buff_rows, details, stat_name) if buffer_baseline else 0
    except (ValueError, TypeError) as error:
        logging.warning("클레압 추천 제외: %s", error)
        return None
    removed_stat = sum(emblem_stat(by_slot.get(slot["slotId"]) or {}, stat_name) for slot in missing) if emblem_stat else 0
    stat_key = STAT_KEYS[stat_name]
    current_top = by_slot.get("JACKET") or {}
    target_top = targets.get("JACKET", current_top)
    changes = None
    if buffer_baseline:
        base_skills = skill_bonuses([current_top], {clean_text(current_top.get("itemId")): current_top}, [], payload.get("jobName", ""))
        target_skills = skill_bonuses([target_top], {clean_text(target_top.get("itemId")): target_top}, [], payload.get("jobName", ""))
        buff_skill = buffer_baseline.get("buffSkillName")
        awake_skill = buffer_baseline.get("awakeningSkillName")
        changes = {
            "currentStatDelta": target_stat - current_stat,
            "switchingStatDelta": buff_stat_delta,
            "buffSkillLevelDelta": 0 if "JACKET" in switching_by_slot else target_skills.get(buff_skill, 0) - base_skills.get(buff_skill, 0),
            "awakeningSkillLevelDelta": target_skills.get(awake_skill, 0) - base_skills.get(awake_skill, 0),
            "baseSkillContributions": skill_contributions(base_skills, buffer_baseline),
            "targetSkillContributions": skill_contributions(target_skills, buffer_baseline),
            "skillContributionScope": "current" if "JACKET" in switching_by_slot else "common",
        }
    return {
        "currentBodyEffects": {stat_key: current_stat},
        "recommendation": {
            **box,
            "kind": "rareAvatarSet", "slot": "아바타", "tier": "클레압", "needCount": 1,
            "effects": {stat_key: target_stat - current_stat - removed_stat},
            "currentEffects": {stat_key: current_stat}, "targetEffects": {stat_key: target_stat},
            "targetAvatarSlots": target_slots,
            "targetAvatarBodyEffects": {stat_key: target_stat},
            "targetTopOptionLevel": 1 if clean_text(target_top.get("optionAbility")) else 0,
            "addedRareTopBottomCount": sum(slot["slotId"] in {"JACKET", "PANTS"} for slot in missing),
            "bufferSimulatorChanges": changes,
            "bufferIndependentAvatarSlots": list(switching_by_slot),
            "removedEmblemStatsBySocket": {
                f"{slot['slotId']}:{index}": emblem_stat({"emblems": [emblem]}, stat_name)
                for slot in missing
                for index, emblem in enumerate((by_slot.get(slot["slotId"]) or {}).get("emblems") or [])
            } if emblem_stat else {},
            "bufferStatScope": "current", "bufferStatGain": target_stat - current_stat - removed_stat,
        },
    }
