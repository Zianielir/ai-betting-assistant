"""Сборка трёх сезонов АПЛ из архивных данных. Никакого обучения моделей."""
import argparse
import csv
import hashlib
import json
import lzma
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from bisect import bisect_left

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REF = DATA / "reference"
SEASONS = ("2023-24", "2024-25", "2025-26")
FIX = ["season", "fixture_id"]
SIDE = FIX + ["team_code"]
KEY = SIDE + ["player_code"]
CLUB = ["season", "team_code", "player_code"]
CUP = ["season", "team_code", "match_date"]
DAY = timedelta(hours=24)
FORMAT = "%Y-%m-%d"
UK = "Europe/London"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(name):
    return pd.read_csv(REF / (name + ".csv"), encoding="utf-8-sig")


def utc(col):
    return pd.to_datetime(col, format="mixed", utc=True)


def london_day(col):
    return col.dt.tz_convert(UK).dt.tz_localize(None).dt.normalize()


def verified(path, digest):
    data = path.read_bytes()
    check(hashlib.sha256(data).hexdigest() == digest, f"Неверная контрольная сумма {path}")
    return data


def stamp(path):
    return datetime.strptime(path, "cache/%Y/%m/%d/%H%M.json.xz").replace(tzinfo=timezone.utc)


def raw_fpl(folder):
    """Проверяем 581 файл. Заново выбираем снимки по полному дереву архива."""
    for r in read("sources").itertuples():
        verified(folder / r.path, r.sha256)
    tree = json.loads((folder / "tree.json").read_bytes())
    check(not tree["truncated"], "Неполный список снимков")
    paths = {stamp(t["path"]): t["path"] for t in tree["tree"]
             if t["path"].endswith(".json.xz")}
    times = sorted(paths)
    games, results, before = [], [], []
    counts = defaultdict(int)
    for season in SEASONS:
        base = folder / "data" / season

        def lookup(name):
            with (base / (name + ".csv")).open(encoding="utf-8-sig", newline="") as fp:
                return {int(r["id"]): r for r in csv.DictReader(fp)}

        teams = lookup("teams")
        fixtures = lookup("fixtures")
        players = lookup("players_raw")
        for fid, f in fixtures.items():
            kick = datetime.fromisoformat(f["kickoff_time"].replace("Z", "+00:00"))
            i = bisect_left(times, kick - DAY) - 1
            check(i >= 0 and kick - DAY - times[i] <= DAY, f"Нет свежего снимка {season}/{fid}")
            for home, side in [(True, "team_h"), (False, "team_a")]:
                tid = int(f[side])
                t = teams[tid]
                games.append((season, fid, int(t["code"]), tid, t["name"], home, int(f["event"]),
                              kick, paths[times[i]], times[i]))
        for gw in range(1, 39):
            seen = set()
            with (base / "gws" / f"gw{gw}.csv").open(encoding="utf-8-sig", newline="") as fp:
                for r in csv.DictReader(fp):
                    if r["position"] == "AM":
                        counts["managers"] += 1
                        continue
                    signature = tuple(r.values())
                    if signature in seen:
                        counts["duplicates"] += 1
                        continue
                    seen.add(signature)
                    fid, pid = int(r["fixture"]), int(r["element"])
                    f = fixtures[fid]
                    home = r["was_home"] == "True"
                    tid = int(f["team_h" if home else "team_a"])
                    opp = int(f["team_a" if home else "team_h"])
                    check(int(f["event"]) == gw and int(r["opponent_team"]) == opp,
                          f"Не совпадает календарь {season}/{fid}")
                    # Указанная в недельной выгрузке команда иногда относится к другой дате.
                    counts["different_club_text"] += int(r["team"] != teams[tid]["name"])
                    results.append((season, fid, int(teams[tid]["code"]), int(players[pid]["code"]),
                                    pid, int(r["minutes"]), int(r["starts"]), r["name"]))
    games = pd.DataFrame(games, columns=SIDE + ["team_id", "team_name", "home", "gw", "kickoff_utc",
                                               "fpl_path", "fpl_snapshot_time"])
    results = pd.DataFrame(results, columns=KEY + ["player_id", "minutes", "fpl_starts", "result_name"])
    for path, block in games.groupby("fpl_path"):
        doc = json.loads(lzma.decompress((folder / path).read_bytes()))
        current = {e["id"]: "this" if e["is_current"] else "next" for e in doc["events"]
                   if e["is_current"] or e["is_next"]}
        members = defaultdict(list)
        for p in doc["elements"]:
            if p["element_type"] in (1, 2, 3, 4):
                members[p["team_code"]].append(p)
        for r in block.itertuples():
            field = f"chance_of_playing_{current[r.gw]}_round"
            for p in members[r.team_code]:
                before.append((r.season, r.fixture_id, r.team_code, p["code"], p["id"],
                               p["web_name"], p["element_type"], p["status"], p[field],
                               p["now_cost"], float(p["selected_by_percent"]), p.get("news") or None,
                               p.get("news_added"), p.get("team_join_date")))
    before = pd.DataFrame(before, columns=KEY + ["snapshot_id", "fpl_web_name", "fpl_element_type",
                          "fpl_status", "fpl_chance_playing", "price", "popularity",
                          "news", "news_added", "team_join_date"])
    for col in ["news_added", "team_join_date"]:
        before[col] = utc(before[col])
    print("Контроль недельных выгрузок FPL", dict(counts))
    return {"games": games, "snapshots": before, "results": results}


def raw_pl(folder):
    """Личные коды берём непосредственно из схемы расстановки и событий матча АПЛ."""
    rows = []
    for r in read("protocols").itertuples():
        m = r.match_id
        sheets = json.loads(verified(folder / f"{m}-lineups.json", r.lineup_sha256))
        events = json.loads(verified(folder / f"{m}-events.json", r.events_sha256))
        for side in ("home", "away"):
            team = sheets[side + "_team"]
            eleven = {int(p) for line in team["formation"]["lineup"] for p in line}
            bench = set(map(int, team["formation"]["subs"]))
            came = {int(s["playerOnId"]) for s in events[side + "Team"]["subs"] if s.get("playerOnId")}
            check(len(eleven) == 11 and not eleven & bench and came <= bench, f"Протокол {m}")
            profiles = {int(p["id"]): p.get("knownName") or
                        (p.get("firstName", "") + " " + p.get("lastName", "")).strip()
                        for p in team["players"] if p.get("id")}
            for p in sorted(eleven | bench):
                rows.append((r.season, r.fixture_id, int(team["teamId"]), p,
                             int(p in eleven), int(p in came), profiles.get(p)))
    return pd.DataFrame(rows, columns=KEY + ["starts", "came_on", "squad_name"])


def inputs(args):
    # Для автономной сборки достаточно компактных извлечений из исходных файлов.
    tables = raw_fpl(args.raw_fpl) if args.raw_fpl else {}
    if args.raw_pl:
        tables["squads"] = raw_pl(args.raw_pl)
    for name in ("games", "snapshots", "results", "squads"):
        path = REF / (name + ".parquet")
        if name not in tables:
            tables[name] = pd.read_parquet(path)
        elif args.save_extracts:
            tables[name].to_parquet(path, index=False, compression="zstd")
    return tables


def games_with_cutoff(games):
    games = games.copy()
    games["fpl_prediction_time"] = games.kickoff_utc - DAY
    games["match_date"] = london_day(games.kickoff_utc)
    snap = read("snapshots").set_index("path")
    commit = utc(games.fpl_path.map(snap.commit_utc))
    age = games.fpl_prediction_time - games.fpl_snapshot_time
    check((age.gt(timedelta(0)) & age.le(DAY) &
           commit.lt(games.fpl_prediction_time)).all(), "Время снимка или его публикации")
    check(games.fpl_snapshot_time.eq(utc(games.fpl_path.map(snap.snapshot_utc))).all(),
          "Дата снимка не соответствует манифесту")
    return games


def known_event(frame, events, keys, fields, prefix):
    """Более поздняя публикация не меняет прошлые решения."""
    dates = frame[keys].assign(row=frame.index, cutoff=frame.fpl_prediction_time,
                                day=london_day(frame.fpl_prediction_time))
    e = dates.merge(events, on=keys, how="inner")
    e["effective"] = pd.to_datetime(e.effective_date)
    e["published"] = utc(e.available_utc)
    good = e.published.lt(e.cutoff) & e.effective.le(e.day)
    e = e[good].sort_values(["row", "effective", "published"], kind="stable")
    last = e.drop_duplicates("row", keep="last").set_index("row")
    return last[["effective", "published", *fields]].add_prefix(prefix + "_")


def prior_squads(frame, games, squads):
    """Предыдущая заявка может опровергнуть устаревшую новость об уходе."""
    prior = squads[KEY].merge(games[SIDE + ["kickoff_utc"]], on=SIDE, validate="m:1")
    # Начисляем запас в три часа на завершение прошлой встречи.
    prior["available"] = prior.kickoff_utc + timedelta(hours=3)
    dates = frame[CLUB + ["fpl_prediction_time"]].sort_values("fpl_prediction_time")
    dates["row"] = dates.index
    match = pd.merge_asof(dates, prior.sort_values("available"), by=CLUB,
                          left_on="fpl_prediction_time", right_on="available",
                          allow_exact_matches=False)
    return match.set_index("row").kickoff_utc.reindex(frame.index)


def selection(tables, games):
    """Этап отбора. Текущие минуты и состав в него не подаются."""
    pool = tables["snapshots"].copy()
    arrivals = read("arrivals")
    arrivals["arrival_time"] = utc(arrivals.available_utc)
    # Для каждого официального новичка рассматриваем все матчи клуба до первого
    # появления в снимке FPL. Порядок задаётся датами, независимо от результата.
    arrivals = arrivals.merge(games[SIDE + ["fpl_prediction_time"]],
                              on=["season", "team_code"], validate="m:m")
    arrivals = arrivals.loc[arrivals.arrival_time.lt(arrivals.fpl_prediction_time) &
                            pd.to_datetime(arrivals.effective_date).le(
                                london_day(arrivals.fpl_prediction_time))]
    arrivals = arrivals.merge(pool[KEY + ["snapshot_id"]], on=KEY, how="left", validate="1:1")
    arrivals.sort_values("fpl_prediction_time", inplace=True)
    arrivals["listed"] = arrivals.snapshot_id.notna()
    arrivals = arrivals.loc[~arrivals.groupby(CLUB).listed.cummax()]
    pool = pool.merge(arrivals[KEY + ["position", "player", "arrival_time"]], on=KEY,
                      how="outer", validate="1:1")
    pool["in_prematch"] = pool.snapshot_id.notna()
    check(pool.loc[pool.in_prematch, "arrival_time"].isna().all(), "Повтор новичка в FPL")
    pool["position_code"] = pool.fpl_element_type.fillna(pool.position)
    pool["candidate_name"] = pool.fpl_web_name.fillna(pool.player)
    pool = pool.merge(games, on=SIDE, validate="m:1")
    events = read("movements")
    entries = events.loc[events.kind.ne("exit")]
    pool = pool.join(known_event(pool, entries, CLUB, ["kind"], "move"))
    pool = pool.join(known_event(pool, events[events.use_for_selection.eq(1)],
                                 CLUB, ["kind", "event_id", "expired_loan"], "notice"))
    past = prior_squads(pool, games, tables["squads"])
    # Травма, дисквалификация и риск пропустить игру не означают уход из клуба.
    pattern = (r"transfer|loan|releas|retir|joined|signed|contract|depart|moved?|"
               r"left the club|season long to|loaened|permanent")
    news = pool.fpl_status.eq("u") & pool.news.str.contains(pattern, case=False, na=False)
    check(pool.loc[news, "news_added"].lt(pool.loc[news, "fpl_snapshot_time"]).all(),
          "Неизвестно время новости об уходе")
    exit_news = pool.news_added.where(news)
    # Поздно отредактированную запись о старом событии не считаем новым переходом.
    when = pool.notice_published.where(pool.notice_kind.eq("exit"))
    blocked = when.notna() & ~(past.gt(when) | pool.arrival_time.gt(when))
    returned = pool.notice_kind.isin(["return", "transfer", "loan"]) & (
        pool.notice_published.gt(exit_news) | pool.notice_effective.gt(london_day(exit_news)))
    # Известный срок старой аренды важнее запоздалой новости о ней в FPL.
    for club in pool.notice_expired_loan.dropna().unique():
        returned |= pool.notice_expired_loan.eq(club) & pool.news.str.contains(
            club, regex=False, case=False, na=False)
    after = past.gt(exit_news)
    pool["candidate_reason"] = np.select(
        [blocked, ~pool.in_prematch, news & returned, news & after, news],
        ["club_exit", "official_arrival", "club_return", "prior_squad", "fpl_exit"],
        default="listed")
    pool["candidate_24h"] = ~pool.candidate_reason.isin(["club_exit", "fpl_exit"])
    return pool


def league_rows(tables):
    games = games_with_cutoff(tables["games"])
    pool = selection(tables, games)
    results, squads = tables["results"].copy(), tables["squads"]
    # Одно исправление минут по событию замены в официальном протоколе.
    fix = (results.season.eq("2024-25") & results.fixture_id.eq(239) &
           results.team_code.eq(36) & results.player_code.eq(487117))
    check(results.loc[fix, "minutes"].tolist() == [0], "Проверить исправление минут Фергюсона")
    results.loc[fix, "minutes"] = 17
    # Восстанавливаем исходные номера строк по порядку сезонных кодов FPL.
    ids = tables["snapshots"][KEY + ["snapshot_id"]].merge(results, on=KEY, how="outer",
                                                          validate="1:1")
    ids["player_id"] = ids.player_id.fillna(ids.snapshot_id)
    ids = ids.merge(games[SIDE + ["team_id", "kickoff_utc"]], on=SIDE, validate="m:1")
    ids.sort_values(["kickoff_utc", "fixture_id", "team_id", "player_id"], inplace=True)
    ids["source_row_id"] = np.arange(1, len(ids) + 1)
    ids["in_protocol"] = ids.minutes.notna()
    # Сохраняем также футболистов протокола вне списка кандидатов.
    facts = ids[KEY + ["source_row_id", "minutes", "in_protocol", "fpl_starts", "result_name"]].merge(
        squads, on=KEY, how="outer", validate="1:1")
    facts = facts.merge(pool.drop(columns=games.columns.difference(SIDE)), on=KEY,
                        how="outer", validate="1:1")
    facts["in_pl_squad"] = facts.starts.notna()
    for col in ["starts", "came_on"]:
        facts[col] = facts[col].fillna(0).astype("int8")
    for col in ["in_protocol", "in_prematch", "candidate_24h"]:
        facts[col] = facts[col].eq(True)
    facts["candidate_reason"] = facts.candidate_reason.fillna("outside_pool")
    # Ноль подтверждён только потому, что проверена полнота обоих составов.
    check(squads.groupby(SIDE).starts.sum().eq(11).all() and
          set(map(tuple, games[SIDE].values)) == set(map(tuple, squads[SIDE].values)),
          "Есть неполный протокол")
    print("Расхождения starts с недельными файлами FPL",
          int((facts.in_protocol & facts.starts.ne(facts.fpl_starts)).sum()))
    facts = facts.merge(games, on=SIDE, validate="m:1")
    facts = facts.join(known_event(facts, read("coaches"), ["season", "team_code"],
                                  ["interim", "coach"], "coach"))
    facts.rename(columns={"coach_coach": "coach_name", "notice_event_id": "notice_id"},
                 inplace=True)
    # Итоги 2022/23 нужны только для первой игры 2023/24. Остальные сезоны есть в таблице.
    previous = read("section9_history")
    previous.columns = ["team_code", "player_code", "prev_minutes", "prev_starts",
                        "spring_starts", "played_epl", "same_club", "new_club_epl"]
    first = facts.groupby(["season", "team_code"]).kickoff_utc.transform("min")
    opening = facts.loc[(facts.season == SEASONS[0]) & facts.kickoff_utc.eq(first), KEY]
    prior = opening.merge(previous, on=["team_code", "player_code"], validate="1:1")
    facts = facts.merge(prior, on=KEY, how="left", validate="1:1")
    facts["player_name"] = facts.candidate_name.fillna(facts.result_name).fillna(facts.squad_name)
    facts["category"] = "league"
    return facts.sort_values(["kickoff_utc", "fixture_id", "team_code", "player_code"])


def additional_rows():
    cups = read("cups")
    xi = pd.read_parquet(REF / "cup_xi.parquet").rename(columns={"started": "starts"})
    check(not cups.duplicated(CUP).any(), "Повтор команды в один день в кубках")
    extra = xi.merge(cups[CUP + ["category", "team_name"]], on=CUP, how="left", validate="m:1")
    check(extra.category.notna().all() and len(extra[CUP].drop_duplicates()) == len(cups),
          "Нет протокола или календарной записи кубка")
    # Прерванная игра учитывается только в календаре. В обучающую выборку она не входит.
    game = read("abandoned").assign(category="abandoned")
    extra = pd.concat([extra, game[CUP + ["category", "team_name"]]], ignore_index=True)
    extra["match_date"] = pd.to_datetime(extra.match_date, format=FORMAT)
    return extra


COLUMNS = """season team_code fixture_id player_code source_row_id kickoff_utc home starts
minutes in_prematch in_protocol candidate_24h fpl_element_type fpl_prediction_time
fpl_snapshot_time fpl_status fpl_chance_playing team_name fpl_web_name fpl_path
move_effective move_published move_kind coach_effective coach_published coach_interim
price popularity prev_minutes prev_starts spring_starts played_epl same_club new_club_epl
match_date category came_on player_name position_code candidate_reason notice_id
in_pl_squad coach_name""".split()


def assemble(league):
    extra = additional_rows()
    types = {c: "Int64" for c in ["team_code", "fixture_id", "player_code", "source_row_id",
                                  "notice_id", "coach_interim"]}
    types.update({c: "Int8" for c in ["fpl_element_type", "position_code", "starts", "came_on"]})
    types.update({c: "Int16" for c in ["minutes", "fpl_chance_playing"]})
    types.update({c: "boolean" for c in ["home", "in_prematch", "in_protocol",
                                         "candidate_24h", "in_pl_squad"]})
    full = league[COLUMNS].astype(types)
    other = extra.reindex(columns=COLUMNS).astype(full.dtypes.to_dict())
    return pd.concat([full, other], ignore_index=True)


def validate(data, tables):
    league = data.loc[data.category.eq("league")]
    cand = league.loc[league.candidate_24h]
    check(not league.duplicated(KEY).any() and not league[KEY].isna().any().any(),
          "Неполный или повторяющийся ключ в АПЛ")
    check(not cand.duplicated(FIX + ["player_code"]).any(), "Кандидат в двух клубах")
    check(league.starts.isin([0, 1]).all() and league.came_on.isin([0, 1]).all()
          and (league.starts + league.came_on).le(1).all(), "Ошибка разметки")
    check(league.minutes.dropna().between(0, 90).all() and
          league.minutes.notna().eq(league.in_protocol).all(), "Ошибка минут")
    check(league.minutes.fillna(0).gt(0).eq((league.starts + league.came_on).eq(1)).all(),
          "Минуты не согласуются с выходом игрока на поле")
    check(league.loc[league.starts.eq(1) | league.came_on.eq(1), "in_pl_squad"].all(),
          "Футболист вышел на поле вне заявки")
    for season in SEASONS:
        part = league[league.season.eq(season)]
        sides = part[SIDE + ["home"]].drop_duplicates()
        check(part.fixture_id.nunique() == 380 and len(sides) == 760 and
              len(sides.team_code.unique()) == 20 and sides.groupby("team_code").size().eq(38).all()
              and sides.groupby("fixture_id").home.nunique().eq(2).all(), f"Календарь {season}")
    check(league.groupby(SIDE).starts.sum().eq(11).all() and len(league.groupby(SIDE)) == 2280,
          "Нарушена полнота стартовых составов")
    for col in ["starts", "came_on"]:
        expected = tables["squads"].loc[tables["squads"][col].eq(1), KEY]
        actual = league.loc[league[col].eq(1), KEY]
        check(set(map(tuple, expected.values)) == set(map(tuple, actual.values)),
              f"Расхождение с протоколами по {col}")
    check(cand.position_code.isin([1, 2, 3, 4]).all(), "Позиция кандидата неизвестна")
    gk = cand.position_code.eq(1).groupby([cand[c] for c in SIDE]).sum()
    check(len(gk) == 2280 and gk.ge(1).all() and (cand.groupby(SIDE).size() - gk).ge(10).all(),
          "Нельзя выбрать 1 вратаря и 10 полевых")
    check(league.coach_name.notna().all(), "Нет информации о тренере")
    check((league.kickoff_utc - league.fpl_prediction_time).eq(DAY).all(), "Горизонт прогноза")
    for event in ["move", "coach"]:
        subset = league.loc[league[event + "_published"].notna()]
        check(subset[event + "_published"].lt(subset.fpl_prediction_time).all() and
              subset[event + "_effective"].le(london_day(subset.fpl_prediction_time)).all(),
              f"Будущая информация {event}")
    for col in ["price", "popularity", "fpl_status", "fpl_element_type"]:
        check(league[col].notna().eq(league.in_prematch).all(), f"Не совпадает охват {col}")
    check(league.popularity.dropna().between(0, 100).all() and league.price.dropna().gt(0).all(),
          "Цена или популярность вне диапазона")
    check(league.fpl_chance_playing.dropna().between(0, 100).all(), "Оценка FPL вне диапазона")
    check(not league.loc[~league.in_prematch, "fpl_chance_playing"].notna().any(),
          "Оценка FPL без снимка")
    cups = data.loc[~data.category.isin(["league", "abandoned"])]
    check(cups.groupby(CUP).starts.sum().eq(11).all(), "Стартовые составы в других турнирах")
    check(not cups.dropna(subset=["player_code"]).duplicated(CUP + ["player_code"]).any(),
          "Повтор игрока в кубковом протоколе")
    check((cups.starts + cups.came_on).le(1).all(), "Двойная роль игрока в кубке")
    check(list(data.columns) == COLUMNS and not any(c.startswith("ref_") for c in data),
          "Недопустимые поля")
    # Проверки для типовых пограничных ситуаций.
    hill = league.loc[league.source_row_id.eq(15127)].iloc[0]
    check(hill.candidate_24h and hill.move_effective == pd.Timestamp("2024-01-10")
          and hill.starts == 1 and hill.minutes == 54, "Отзыв из аренды Джеймса Хилла")
    harris = league.loc[league.player_code.eq(515024) & league.team_code.eq(54) &
                        league.kickoff_utc.ge(pd.Timestamp("2026-01-24", tz="UTC"))]
    check(len(harris) == 16 and not harris.candidate_24h.any(), "Повторная аренда Люка Харриса")
    for row in [31081, 72067, 72553]:
        check(league.loc[league.source_row_id.eq(row), "candidate_24h"].tolist() == [True],
              f"Проверить время объявления для строки {row}")
    print("Сезон    Матчи  Строки АПЛ  Кандидаты  Старты  Старты вне списка")
    for s, frame in league.groupby("season"):
        print(s, frame.fixture_id.nunique(), len(frame), int(frame.candidate_24h.sum()),
              int(frame.starts.sum()), int(frame.starts[~frame.candidate_24h].sum()), sep="     ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-fpl", type=Path, help="Дерево исходников FPL по sources.csv")
    parser.add_argument("--raw-pl", type=Path, help="Каталог с JSON протоколов АПЛ")
    parser.add_argument("--save-extracts", action="store_true", help="Обновить извлечения источников")
    parser.add_argument("--output", type=Path, default=DATA / "master_clubs.parquet")
    args = parser.parse_args()
    tables = inputs(args)
    league = league_rows(tables)
    data = assemble(league)
    validate(data, tables)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    temporary = args.output.with_suffix(".parquet.tmp")
    try:
        data.to_parquet(temporary, index=False, compression="zstd")
        pd.testing.assert_frame_equal(data, pd.read_parquet(temporary), check_exact=True)
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Готово. Строк {len(data):,}, полей {data.shape[1]}.")
    print("SHA256", hashlib.sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
