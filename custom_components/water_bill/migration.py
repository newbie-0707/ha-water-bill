"""Conservative, HA-independent legacy mapping. Do not infer a billing period."""
import re
from .const import (CONF_REGION, CONF_SOURCE, CONF_CATEGORY, CONF_DIAMETER,
                    CONF_BASE_OVERRIDE, CONF_SEWER, CONF_LEVY, CONF_NEEDS_REVIEW, CONF_READING_DAY)

GUMI = "kr_gyeongbuk_gumi"
DIAMETERS = {"13","20","25","32","40","50","80","100","150","200","250","300","350","400","500","600","800+"}
CATEGORIES = {"domestic":"가정용","commercial":"일반용","bathhouse":"욕탕용",
              "가정용":"가정용","일반용":"일반용","욕탕용":"욕탕용"}

def migrate_legacy(data: dict, options: dict) -> dict:
    """Map explicit known fields, refuse unknown settings, and hold charges until reviewed."""
    old = {**data, **options}
    authority = str(old.get("authority","")).strip().lower()
    if authority not in {"gumi","gumi_water","gumi_water.py","구미","구미시","구미시 상수도사업소",
                          "구미시 맑은물사업소","경상북도 구미시",GUMI}:
        raise ValueError("Unknown legacy authority; reconfigure explicitly")
    category = CATEGORIES.get(str(old.get("usage_type","")).strip().lower())
    if not category:
        raise ValueError("Unknown legacy usage category; reconfigure explicitly")
    source = str(old.get("usage_sensor","")).strip()
    if not re.fullmatch(r"sensor\.[a-z0-9_]+",source):
        raise ValueError("Missing legacy source sensor")
    raw = str(old.get("pipe_size","none")).strip().lower()
    if old.get("apply_fixed_rate") is False or raw == "none":
        diameter, base = "13", 0
    else:
        diameter = re.sub(r"\s|mm|㎜","",raw).replace("이상","+")
        if diameter not in DIAMETERS:
            raise ValueError("Unknown legacy meter diameter")
        base = -1
    try:
        reading_day = int(old.get("reading_day", 1))
        if not 1 <= reading_day <= 31:
            reading_day = 1
    except (ValueError, TypeError):
        reading_day = 1
    return {
        CONF_READING_DAY: reading_day,
        CONF_REGION:GUMI, CONF_SOURCE:source, CONF_CATEGORY:category,
        CONF_DIAMETER:diameter, CONF_BASE_OVERRIDE:base, CONF_SEWER:True,
        CONF_LEVY:-1, CONF_NEEDS_REVIEW:True,
        "legacy_config":{"data":dict(data),"options":dict(options)},
    }
