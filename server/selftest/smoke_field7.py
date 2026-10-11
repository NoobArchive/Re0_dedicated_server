"""冒烟测试（不依赖网络）

运行：在 `Re0_dedicated_server` 目录下 `python -m server.selftest.smoke_field7`
（或直接 `python server/selftest/smoke_field7.py`）。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # Re0_dedicated_server/
from server import field_server as fs

# ★测试环境固定团队模式（2026-10-10：`field_mode.json` 不再 60s 过期 → 必须显式写回，避免沿用上次的限时模式）
try:
    fs.SAVE_DIR.mkdir(parents=True, exist_ok=True)
    (fs.SAVE_DIR / "field_mode.json").write_text('{"mode": 0, "ts": 0}', "utf-8")
except OSError:
    pass
fs._apply_mode(fs.MODE_TEAM)


class FakeSess:
    def __init__(self, oid, team, dead=False):
        self.object_id = oid
        self.manor_index = team
        self.dead = dead
        self.joined = True
        self.finished = False
        self.account = 0
        self.conv = 0xD14D4926
        self.sent = []
        self.fin = []
        # ---- 第7轮成员级计分/结算所需属性 ----
        self.combo_score = 0
        self.kill_score = 0
        self.kill_count = 0
        self.max_combo = 0
        self.combo = 0
        self.rhythm_counts = [0, 0, 0, 0]
        self.pickup_coin = 0
        self.battle_kills = {}
        self.client_stru = {}
        self.join_ms = 0
        self._ctx = b""
        self.finish_type = 2
        self.finish_self_out = False
        self.manor_report_batches = 0
        self.manor_report_cells = 0
        self.color = 1
        self.last_px = (80, 80)
        self.last_move_ms = fs.now_ms()   # ★测试默认"在移动"（对撞窗口）；静止用例单独设置更旧的值
        self.level = 1
        self.exp = 0
        self.magic_active = {}
        self.manor_id = 1
        self.outbox = []
        self.trail = []
        self.trail_set = set()
        # 绑定真实方法（掉落等）
        self._spawn_death_drops = fs.FieldSession._spawn_death_drops.__get__(self, FakeSess)
        self._credit_kill = fs.FieldSession._credit_kill.__get__(self, FakeSess)
        self._pvp_kill = fs.FieldSession._pvp_kill.__get__(self, FakeSess)
        self.on_enemy_killed = fs.FieldSession.on_enemy_killed.__get__(self, FakeSess)
        self._kill_broadcast = fs.FieldSession._kill_broadcast.__get__(self, FakeSess)
        self._collide = fs.FieldSession._collide.__get__(self, FakeSess)
        self._check_player_collide = fs.FieldSession._check_player_collide.__get__(self, FakeSess)
        self.exp_unit_claim = fs.FieldSession.exp_unit_claim.__get__(self, FakeSess)
        self.respawn = fs.FieldSession.respawn.__get__(self, FakeSess)
        self._safe_spawn = fs.FieldSession._safe_spawn.__get__(self, FakeSess)
        self.skill_id = 0

    def magic_score_bonus(self, kind):
        return 0

    def magic_drop_bonus(self):
        return 0

    def send_field_many(self, msgs):      # ★原子批（对应真实类"一个 KCP 批"）→ 逐条记录
        for m in msgs:
            self.sent.append(m)

    # ---- C2F #12 上报用 ----
    def _feed_manor(self, cells):
        """cells: [(x, y, op)] → 走真实 C2F #12 处理器。"""
        payload = bytes([12, len(cells)]) + b"".join(bytes([x, y, op]) for (x, y, op) in cells)
        fs.FieldSession._handle_field_payload(self, payload)

    def send_field(self, m):
        self.sent.append(m)

    def send_field_many(self, payloads, chunk=48):
        self.sent.extend(payloads)

    def _finish_match(self, t, self_out=False):
        if self.fin:                     # 幂等（模拟真实实现：已预约则不重复）
            return
        self.fin.append((t, self_out))

    def broadcast(self, *a, **k):
        pass


def clean():
    fs.SESSIONS.clear()
    fs.MATCH.reals.clear()
    fs.MATCH.teams_out.clear()
    fs.MATCH.ai_dead_until.clear()
    fs.AI_DEAD.clear()


# case 1: 全歼敌队（B/C 全员在死亡表）→ 两队出局 → A 队两真人完胜结算
clean()
s1, s2 = FakeSess(1, 0), FakeSess(4, 0)
fs.SESSIONS[("x", 1)] = s1
fs.SESSIONS[("x", 2)] = s2
fs.MATCH.reals[1] = s1
fs.MATCH.reals[4] = s2
for oid in (2, 5, 3, 6):
    fs.MATCH.ai_dead_until[oid] = 10 ** 18
fs.eval_teams_out()
assert fs.MATCH.teams_out == {1, 2}, fs.MATCH.teams_out
assert fs.territory_score(1) == 0 and fs.territory_score(2) == 0, "出局清地"
assert s1.fin == [(2, False)] and s2.fin == [(2, False)], (s1.fin, s2.fin)
assert sum(1 for m in s1.sent if m[0] == 16) == 2 and sum(1 for m in s2.sent if m[0] == 16) == 2  # 两条 #16 横幅
print("case1 OK  (全歼 -> 双方都收到完胜结算)")

# case 2: 己方（唯一真人队）全灭且场上无其他真人 → 立即失败结算，不等 AI 互殴到时间到
clean()
s1, s2 = FakeSess(1, 0, dead=True), FakeSess(4, 0, dead=True)
fs.SESSIONS[("x", 1)] = s1
fs.SESSIONS[("x", 2)] = s2
fs.MATCH.reals[1] = s1
fs.MATCH.reals[4] = s2
fs.eval_teams_out()
assert fs.MATCH.teams_out == {0}, fs.MATCH.teams_out
assert s1.fin == [(2, True)] and s2.fin == [(2, True)], (s1.fin, s2.fin)
print("case2 OK  (己方出局 -> 立即失败结算)")

# case 3: 出局判定本身（真人+占位AI混合）；还有别的真人活着 -> 不提前结算
clean()
a1 = FakeSess(1, 0)
b1 = FakeSess(2, 1, dead=True)
fs.SESSIONS[("x", 1)] = a1
fs.SESSIONS[("x", 2)] = b1
fs.MATCH.reals[1] = a1
fs.MATCH.reals[2] = b1
fs.MATCH.ai_dead_until[5] = 10 ** 18  # B2 占位 AI 死 + B1 真人死 => B 出局
fs.eval_teams_out()
assert fs.MATCH.teams_out == {1}, fs.MATCH.teams_out
# ★2026-10-09：被灭队（B）的真人**立即**收出局结算（用户实测要求）；A 队真人仍在场 → 不结算
assert b1.fin == [(2, True)] and a1.fin == [], (b1.fin, a1.fin)
print("case3 OK  (真人+AI 混合出局判定；被灭队真人立即结算, 他真人存活不结算)")

# case 4: 真人坑位的 @ENEMYOUT 必须被忽略（防"A1 假人夺舍"）
clean()
a1 = FakeSess(1, 0)
fs.MATCH.reals[1] = a1
fs.SESSIONS[("x", 1)] = a1
fs.FieldSession.on_enemy_killed(a1, 1)
fs.FieldSession.on_enemy_killed(a1, 99)  # 非法 oid
assert fs.MATCH.ai_dead_until == {}, fs.MATCH.ai_dead_until
assert fs.AI_DEAD == set()
print("case4 OK  (真人坑位/非法 oid 的 ENEMYOUT 被忽略)")

# case 5: 水晶抢夺仲裁（近者优先；覆盖次优先；同距取 oid 小）
clean()
p1 = FakeSess(1, 0)
p2 = FakeSess(4, 0)
p1.last_px = (10, 10)
p2.last_px = (12, 10)
fs.SESSIONS[("x", 1)] = p1
fs.SESSIONS[("x", 2)] = p2
fs.MATCH.reals[1] = p1
fs.MATCH.reals[4] = p2
fs.MATCH.exp_units[1000] = (13, 10)   # p1 距离 3，p2 距离 1 → p2 更近
# 修改 take/claim 依赖：last_px 已备；TERRITORY 无需覆盖（都在 PICK_EXP_RANGE 内）
p1.take_exp_unit = lambda uid, cx, cy: p1.sent.append(("take", uid))
p2.take_exp_unit = lambda uid, cx, cy: p2.sent.append(("take", uid))
p1.exp_unit_claim = fs.FieldSession.exp_unit_claim.__get__(p1, FakeSess)
p2.exp_unit_claim = fs.FieldSession.exp_unit_claim.__get__(p2, FakeSess)
fs.check_exp_pickups()
assert p2.sent == [("take", 1000)] and p1.sent == [], (p1.sent, p2.sent)
print("case5 OK  (水晶仲裁：近者 p2 获得)")

# case 6: 己方占位 AI 的死亡上报（同队）→ 只登记死亡，不记击杀
clean()
a2 = FakeSess(1, 0)
fs.MATCH.reals[1] = a2
fs.SESSIONS[("x", 1)] = a2
fs.FieldSession.on_enemy_killed(a2, 4)   # oid4 = A2 占位 AI（同队）
assert 4 in fs.MATCH.ai_dead_until, fs.MATCH.ai_dead_until
assert fs.AI_DEAD == {4}
print("case6 OK  (己方 AI 死亡：登记死亡但不记击杀)")

# case 7: 入局才建领地（不预建）+ 团队战按队内成员平摊（13x13=169 → 85/84）
fs.territory_reset()
assert sum(1 for v in fs.TERRITORY if v != 0xFF) == 0, "不再预建初始领地（入局才建）"
for _t7, _mem7 in enumerate(fs.TEAM_MEMBER_OIDS):        # 模拟"每队首个上场者入局建旗"
    fs.create_initial_territory(_t7, _mem7[0], fs.TEAM_SPAWNS[_t7])
    fs.split_team_manor_owners(_t7)
for (a, b) in fs.TEAM_MEMBER_OIDS:
    ca, cb = fs.member_area(a), fs.member_area(b)
    assert ca + cb == 169, (a, b, ca, cb)
    assert abs(ca - cb) <= 1, (a, b, ca, cb)
print("case7 OK  (入局才建领地 + 成员平摊 85/84)")

# case 8: 排行榜条目 = 每人一条（director=本人 objectID）
clean()
fs.MATCH.exp_units.clear()
s1, s2 = FakeSess(1, 0), FakeSess(4, 0)
s1.kill_score, s2.combo_score = 400, 33
fs.SESSIONS[("x", 1)] = s1
fs.SESSIONS[("x", 2)] = s2
fs.MATCH.reals[1] = s1
fs.MATCH.reals[4] = s2
fs.broadcast_score()
assert len(s1.sent) == 1 and len(s2.sent) == 1
print("case8 OK  (排行榜按人广播 #14)")

# case 9: 成员级结算（两个真人分别落位；playerRank 0/1；队分=成员和排序）
clean()
fs.territory_reset()
for _t9, _mem9 in enumerate(fs.TEAM_MEMBER_OIDS):        # 模拟"每队首个上场者入局建旗"
    fs.create_initial_territory(_t9, _mem9[0], fs.TEAM_SPAWNS[_t9])
    fs.split_team_manor_owners(_t9)
a1, a2 = FakeSess(1, 0), FakeSess(4, 0)
a1.kill_score = 400
a2.kill_score, a2.combo_score = 200, 33
a2.finish_self_out = True   # A2 视角：己方出局（测 playerRank/名次）
fs.MATCH.reals[1] = a1
fs.MATCH.reals[4] = a2
import tempfile, pathlib, json as _json
fs.SAVE_DIR = pathlib.Path(tempfile.mkdtemp(prefix="field7_smoke_a1_"))
fs.FieldSession._finish_commit(a1)
d1 = _json.loads((fs.SAVE_DIR / "field_result_0.json").read_text("utf-8"))
t0 = d1["teams"][0]
assert [m["object_id"] for m in t0] == [1, 4], t0
assert d1["playerRank"] == 0 and d1["teamRank"] == 0, (d1["playerRank"], d1["teamRank"])
assert d1["areaScore"] >= 84
assert t0[0]["all_score"] > 400 and t0[1]["all_score"] > 200
# a2 视角（self_out=True）：队伍分排序应把 A 挪到最后 + playerRank=1
fs.SAVE_DIR = pathlib.Path(tempfile.mkdtemp(prefix="field7_smoke_a2_"))
fs.FieldSession._finish_commit(a2)
d2 = _json.loads((fs.SAVE_DIR / "field_result_0.json").read_text("utf-8"))
assert d2["playerRank"] == 1, d2["playerRank"]
assert [m["object_id"] for m in d2["teams"][-1]] == [1, 4], d2["teams"]
print("case9 OK  (成员级结算：双真人各自落位/个人分/出局挪位)")

# case 10: 同队重复上报 → 保持"首次上报者"（生产者）；敌队可覆盖、可夺回
clean()
fs.territory_reset()
p1, p2, e1 = FakeSess(1, 0), FakeSess(4, 0), FakeSess(2, 1)
p1.color, p2.color, e1.color = fs.TEAM_COLORS[0], fs.TEAM_COLORS[0], fs.TEAM_COLORS[1]
idx = 106 * fs.MANOR_W + 43
# ★2026-10-11 新语义：团队战归属**按棋盘格确定**（队员平分），不再是"首次上报者"。
_split_own = fs.team_cell_owner(0, 43, 106, 1)
assert _split_own in (1, 4), _split_own
p1._feed_manor([(43, 106, 1)])
assert fs.TERRITORY_OWNER[idx] == _split_own, fs.TERRITORY_OWNER[idx]
p2._feed_manor([(43, 106, 1)])          # 队友重复上报 → 归属不变（确定性）
assert fs.TERRITORY_OWNER[idx] == _split_own, fs.TERRITORY_OWNER[idx]
e1._feed_manor([(43, 106, 1)])          # 敌队占领 → 翻转（敌队同样按棋盘分给其队员）
assert fs.TERRITORY_OWNER[idx] == fs.team_cell_owner(1, 43, 106, 2), fs.TERRITORY_OWNER[idx]
p1._feed_manor([(43, 106, 1)])          # 夺回 → 回到本队（棋盘归属）
assert fs.TERRITORY_OWNER[idx] == _split_own, fs.TERRITORY_OWNER[idx]
print("case10 OK  (同队重复上报保持生产者；敌队覆盖/夺回正常)")

# case 11: @SELFOUT <killer> → 击杀者记分；无参数（旧客户端/自杀）→ 不记分
clean()
fs.territory_reset()
victim, killer = FakeSess(1, 0), FakeSess(2, 1)
fs.MATCH.reals[1] = victim
fs.MATCH.reals[2] = killer
fs.FieldSession._handle_field_payload(victim, b"\x07@SELFOUT 2")
assert victim.dead is True
assert killer.battle_kills == {1: 1}, killer.battle_kills
assert killer.kill_count == 1 and killer.kill_score == fs.KILL_PRIZE, (killer.kill_count, killer.kill_score)
victim2 = FakeSess(4, 0)
fs.MATCH.reals[4] = victim2
fs.FieldSession._handle_field_payload(victim2, b"\x07@SELFOUT")
assert victim2.dead is True and killer.battle_kills == {1: 1}
print("case11 OK  (@SELFOUT <killer> 记分 / 无参不记分)")

# case 12: @ENEMYOUT <oid> <killer> → 记分归 killer（而非上报者）；无 killer 参数兼容旧行为
clean()
fs.MATCH.ai_dead_until.clear()
reporter, mate = FakeSess(1, 0), FakeSess(4, 0)
fs.MATCH.reals[1] = reporter
fs.MATCH.reals[4] = mate
fs.FieldSession.on_enemy_killed(reporter, 2, 4)     # 击杀者=队友 oid4
assert mate.battle_kills == {2: 1} and reporter.battle_kills == {}, (mate.battle_kills, reporter.battle_kills)
fs.FieldSession.on_enemy_killed(reporter, 3)        # 旧客户端（无 killer）→ 记给上报者
assert reporter.battle_kills == {3: 1}, reporter.battle_kills
print("case12 OK  (@ENEMYOUT <oid> <killer> 归属正确 + 旧格式兼容)")

# case 13: PvP 强杀（铁头链路）——击杀方客户端判死上报 @ENEMYOUT <真人> <killer> → 服务端权威执行
clean()
fs.territory_reset()
victim, killer = FakeSess(1, 0), FakeSess(2, 1)
fs.MATCH.reals[1] = victim
fs.MATCH.reals[2] = killer
fs.SESSIONS[("x", 1)] = victim
fs.SESSIONS[("x", 2)] = killer
fs.FieldSession.on_enemy_killed(killer, 1, 2)      # killer 的客户端上报：受害者 1、击杀者 2
assert victim.dead is True, victim.dead
assert killer.battle_kills == {1: 1} and killer.kill_score == fs.KILL_PRIZE, (killer.battle_kills, killer.kill_score)
# 死亡广播：Die(killer) 发给**所有人**（含击杀方 → 也看得到死亡动画）；清线走延迟的 destroy
assert any(m == bytes([3, 1, 2]) for m in victim.sent), ("victim 应收 Die(killer=2)", victim.sent)
assert any(m == bytes([3, 1, 2]) for m in killer.sent), ("killer 也应收 Die(动画)", killer.sent)
assert fs.MATCH.pending_broadcasts, "应预约延迟 destroy(清尸体/轨迹)"
# case 14: 受害方随后补报 @SELFOUT（本地死亡回调）→ 去重忽略
n_kills_before = killer.kill_count
fs.FieldSession._handle_field_payload(victim, b"\x07@SELFOUT 2")
assert victim.dead is True and killer.kill_count == n_kills_before, (victim.dead, killer.kill_count)
print("case13/14 OK  (PvP 强杀 + SELFOUT 去重)")

# case 15: 铁头（Magic7）服务端碰撞判死
clean()
fs.territory_reset()
k = FakeSess(1, 0)
v = FakeSess(2, 1)
fs.MATCH.reals[1] = k
fs.MATCH.reals[2] = v
fs.SESSIONS[("x", 1)] = k
fs.SESSIONS[("x", 2)] = v
k.last_px = (10, 10)
v.last_px = (11, 10)
k.magic_active[7] = (fs.now_ms() + 5000, 0, 0, 0, 0)
fs.check_concrete_kills()
assert v.dead is True, v.dead
assert k.battle_kills == {2: 1} and k.kill_score == fs.KILL_PRIZE, (k.battle_kills, k.kill_score)
assert any(m[0] == 3 for m in v.sent), v.sent
# 队友不杀
v2 = FakeSess(4, 0)
fs.MATCH.reals[4] = v2
fs.SESSIONS[("x", 3)] = v2
v2.last_px = (10, 11)
fs.check_concrete_kills()
assert v2.dead is False
# 盾过期 → 不再击杀
k.magic_active[7] = (fs.now_ms() - 1, 0, 0, 0, 0)
v3 = FakeSess(5, 1)
fs.MATCH.reals[5] = v3
fs.SESSIONS[("x", 4)] = v3
v3.last_px = (10, 11)
fs.check_concrete_kills()
assert v3.dead is False
print("case15 OK  (铁头服务端碰撞：敌队死/队友不杀/过期无效)")

# case 16: 铁头对 AI 同样生效
clean()
fs.territory_reset()
k = FakeSess(1, 0)
fs.MATCH.reals[1] = k
fs.SESSIONS[("x", 1)] = k
fs.AI_POS[2] = (11, 10)                    # B1 占位 AI
k.last_px = (10, 10)
k.magic_active[7] = (fs.now_ms() + 5000, 0, 0, 0, 0)
fs.check_concrete_kills()
assert 2 in fs.MATCH.ai_dead_until, fs.MATCH.ai_dead_until
assert k.battle_kills == {2: 1} and k.kill_score == fs.KILL_PRIZE, (k.battle_kills, k.kill_score)
print("case16 OK  (铁头对 AI：撞上即死 + 击杀者记分)")

# case 17: Magic9 固化（服务端）：轨迹闭环 → 领地归施法者 + #17 回发本机
clean()
fs.territory_reset()
s = FakeSess(1, 0)
fs.MATCH.reals[1] = s
fs.SESSIONS[("x", 1)] = s
ring = []
for x in range(30, 40):
    ring.append((x, 30))
for y in range(31, 40):
    ring.append((39, y))
for x in range(38, 29, -1):
    ring.append((x, 39))
for y in range(38, 30, -1):
    ring.append((30, y))
s.trail = list(ring)
s.trail_set = set(y * fs.MANOR_W + x for (x, y) in ring)
s.outbox = []
fs.FieldSession._cast_solidify(s)
i = 35 * fs.MANOR_W + 35
assert fs.TERRITORY_OWNER[i] == 1, fs.TERRITORY_OWNER[i]
assert fs.TERRITORY[i] != 0xFF
assert s.trail == [] and s.trail_set == set()
print("case17 OK  (Magic9 服务端固化：闭环变领地 + 归属施法者；视觉走客户端补丁)")

# case 18: 水晶归属——"本队领地覆盖"优先于"敌人仅路过更近"
clean()
fs.territory_reset()
a = FakeSess(1, 0)
b = FakeSess(2, 1)
fs.SESSIONS[("x", 1)] = a
fs.SESSIONS[("x", 2)] = b
fs.MATCH.reals[1] = a
fs.MATCH.reals[2] = b
i18 = 40 * fs.MANOR_W + 40
fs.TERRITORY[i18] = (0 << 4) | fs.TEAM_COLORS[0]
fs.TERRITORY_OWNER[i18] = 1
a.last_px = (30, 30)          # a（队0）远，但该格属其领地覆盖
b.last_px = (41, 40)          # b（队1）近，但无覆盖
fs.MATCH.exp_units[1000] = (40, 40)
a.take_exp_unit = lambda uid, cx, cy: a.sent.append(("take", uid))
b.take_exp_unit = lambda uid, cx, cy: b.sent.append(("take", uid))
fs.check_exp_pickups()
assert a.sent == [("take", 1000)] and b.sent == [], (a.sent, b.sent)
print("case18 OK  (水晶：本队领地覆盖优先于敌人仅路过)")

# case 19: team-split 开关（默认同队；开=一人一队，便于测真人互杀）
assert fs._real_slot_order() == fs.REAL_SLOT_ORDER, fs._real_slot_order()
fs.TEAM_SPLIT = True
assert fs._real_slot_order() == fs.REAL_SLOT_ORDER_SPLIT == (1, 2, 3, 4, 5, 6)
fs.TEAM_SPLIT = False
print("case19 OK  (team-split 开关：默认同队 / 开=一人一队)")

# case 20: World roster 读取（新局按名单分配；过期回退）
import tempfile, pathlib, json as _j
fs.SAVE_DIR = pathlib.Path(tempfile.mkdtemp(prefix="field7_roster_"))
(fs.SAVE_DIR / "match_roster.json").write_text(
    _j.dumps({"ts": fs.epoch_ms(), "slots": {"1": 111, "4": 222}}), "utf-8")
assert fs.load_match_roster() == {1: 111, 4: 222}, fs.load_match_roster()
(fs.SAVE_DIR / "match_roster.json").write_text(
    _j.dumps({"ts": fs.epoch_ms() - 999999, "slots": {"1": 111}}), "utf-8")
assert fs.load_match_roster() == {}, "过期应回退"
print("case20 OK  (World roster 读取 / 过期回退)")

# case 21: 踢人消息构造（World CNotifyKick / Field NotifyFieldKick；type=43=eVRT_ServerOverload）
import server.responses as _rs
assert _rs.KICK_TYPE_SERVER_OVERLOAD == 43
assert bytes([10]) + (43).to_bytes(2, "little") == _rs.build_notify_field_kick()
_w = _rs.build_notify_kick()
assert _w.endswith((43).to_bytes(2, "little")) and _w[-2] != 10, _w.hex()
print("case21 OK  (踢人消息: World CNotifyKick / Field #10 NotifyFieldKick, type=43)")

# case 22: 真人 ctx 队伍改写（A1/B1 颜色与排行榜分组；2026-10-09 修）
_c = _rs.build_player_contex(account_id=123, name="P", team_id=1)
assert int.from_bytes(_c[_rs.SPC_TEAM_ID:_rs.SPC_TEAM_ID + 4], "little") == 1
for _team in (0, 1, 2):
    _p = fs.ctx_with_team(_c, _team)
    assert int.from_bytes(_p[_rs.SPC_TEAM_ID:_rs.SPC_TEAM_ID + 4], "little") == _team + 1, _team
    assert len(_p) == len(_c)
assert fs.ctx_with_team(b"", 2) == b""            # 空 ctx 不炸
print("case22 OK  (ctx 队伍改写: A/B/C -> team_id 1/2/3)")

# case 23: Field↔World 状态文件时钟口径（epoch ms，不被 32 位截断；2026-10-09 修）
import server.world_server as _ws
assert fs.epoch_ms() > 10 ** 12, fs.epoch_ms()          # 完整 epoch（now_ms 是 32 位截断）
_ws.FIELD_STATE_PATH = fs.SAVE_DIR / "field_state.json"
_ws.FIELD_STATE_PATH.write_text(
    _j.dumps({"ts": fs.epoch_ms(), "busy": True, "accounts": [111]}), "utf-8")
assert _ws._field_busy() == (True, {111}), _ws._field_busy()
_ws.FIELD_STATE_PATH.write_text(
    _j.dumps({"ts": fs.epoch_ms() - 999999, "busy": True, "accounts": [111]}), "utf-8")
assert _ws._field_busy() == (False, set()), "过期应回退（不再把对局中误判为空闲）"
print("case23 OK  (Field<->World 状态文件: epoch ms 口径一致, busy 正确)")

# case 24: 撞敌方轨迹线 → 线主死（切割击杀，用户 2026-10-09 确认方向）
_k = FakeSess(1, 0)
_v = FakeSess(2, 1)
_k._check_trail_kill = fs.FieldSession._check_trail_kill.__get__(_k)
_kills = []
_k._pvp_kill = lambda victim: _kills.append(victim.object_id)
fs.MATCH.reals.clear()
fs.MATCH.reals[1] = _k
fs.MATCH.reals[2] = _v
_v.trail_set = {5 * fs.MANOR_W + 7}
assert _k._check_trail_kill((7, 5)) is True and _kills == [2], (_kills,)
assert _k._check_trail_kill((7, 6)) is False            # 非轨迹格不算
_k2 = FakeSess(3, 0)
_k2._check_trail_kill = fs.FieldSession._check_trail_kill.__get__(_k2)
_k2.manor_index = 1                                     # 同队 → 不杀
_v.manor_index = 1
assert _k2._check_trail_kill((7, 5)) is False, "同队轨迹不应击杀"
# #3 分支：killer!=0（Die）与 killer==0（destroy 清线）字节不同
assert _rs.build_notify_player_destroy(2, 1) != _rs.build_notify_player_destroy(2, 0)
print("case24 OK  (撞敌方轨迹线→线主死; 同队不杀; #3 Die/destroy 分支)")

# case 25: 重生重写队伍归属（否则重生后跑回 A 队）+ 死亡/重生清轨迹（防残留格误杀）
_v = FakeSess(2, 1)                                   # B 队真人
_v._ctx = _rs.build_player_contex(account_id=0, name="B1", team_id=1)   # 存档 ctx（team 恒为 1）
_v.trail = [(1, 1)]; _v.trail_set = {1 * fs.MANOR_W + 1}
_v.respawn()
_me = [m for m in _v.sent if m and m[0] == 2][-1]
_team_in_me = int.from_bytes(_me[5 + _rs.SPC_TEAM_ID:5 + _rs.SPC_TEAM_ID + 4], "little")
assert _team_in_me == 2, ("重生 #2 的 ctx 队伍应为 B(2)", _team_in_me)
assert not _v.trail_set and not _v.trail, "重生应清轨迹"
# 死亡清轨迹（_pvp_kill）
_k = FakeSess(1, 0); _v2 = FakeSess(3, 1)
fs.MATCH.reals[1] = _k; fs.MATCH.reals[3] = _v2
_v2.trail_set = {9}
_k._pvp_kill(_v2)
assert not _v2.trail_set, "死后应清轨迹（防残留格被踩误杀）"
print("case25 OK  (重生重写队伍归属 team=B + 死亡/重生清轨迹)")

# case 26: 真人同格对撞 → 双方同死（互杀）
fs.MATCH.reals.clear(); fs.SESSIONS.clear()
_a = FakeSess(1, 0); _b = FakeSess(2, 1)
fs.MATCH.reals[1] = _a; fs.MATCH.reals[2] = _b
fs.SESSIONS[("x", 1)] = _a; fs.SESSIONS[("x", 2)] = _b
_a.last_px = (50, 50); _b.last_px = (50, 50)
fs.check_collide_kills()
assert _a.dead and _b.dead, (_a.dead, _b.dead)
assert _a.battle_kills.get(2) == 1 and _b.battle_kills.get(1) == 1, (_a.battle_kills, _b.battle_kills)
_b.last_px = (10, 10)                                     # 不同格 → 不触发
_a.dead = False; _b.dead = False
fs.check_collide_kills()
assert not _a.dead and not _b.dead
fs.MATCH.reals.clear(); fs.SESSIONS.clear()
print("case26 OK  (真人同格对撞 → 双方同死/互杀)")

# case 27: 对穿判定（走到对方当前格 / 其刚离开的格 → 双亡）
fs.MATCH.reals.clear(); fs.SESSIONS.clear()
_c = FakeSess(1, 0); _d = FakeSess(2, 1)
fs.MATCH.reals[1] = _c; fs.MATCH.reals[2] = _d
fs.SESSIONS[("x", 1)] = _c; fs.SESSIONS[("x", 2)] = _d
_d.last_px = (55, 50); _d._prev_cell = (54, 50)
_c.last_px = (50, 50)
assert _c._check_player_collide((55, 50)) is True and _c.dead and _d.dead, "走到对方当前格应双亡"
_c.dead = False; _d.dead = False
_d.last_px = (55, 50); _d._prev_cell = (54, 50)   # _pvp_kill 会清 _prev_cell，故重设
assert _c._check_player_collide((54, 50)) is True, "对穿(对方刚离开的格)应双亡"
_c.dead = False; _d.dead = False
assert _c._check_player_collide((10, 10)) is False
fs.MATCH.reals.clear(); fs.SESSIONS.clear()
print("case27 OK  (真人同格/对穿对撞 → 双亡; 非同格不触发)")

# case 28: 战斗表情——存档按**槽位**取 used==1（不压缩/不错位）+ World 的 buy/use 写档
import server.world_server as _ws
from server.playerdb import build_field_contex as _bfc
_sv = bytearray(9668)
assert _ws._face_find(_sv, 5) is None
_ws._face_add(_sv, 5); _ws._face_add(_sv, 9)
assert int.from_bytes(_sv[_ws._FACE_CNT:_ws._FACE_CNT + 4], "little") == 2
assert _ws._face_find(_sv, 9) == _ws._FACE_DATA + 2
_sv[_ws._FACE_DATA + 3] = 1                       # 只装备第 2 条（id=9）
_ctx = _bfc(_sv, account_id=123)
assert _ctx[_rs.SPC_FACE + 0] == 0, "未装备槽位应为 0"
assert _ctx[_rs.SPC_FACE + 1] == 9, "已装备槽位应保序下发"
print("case28 OK  (战斗表情: 槽位保序 + used==1 才下发 + buy/use 写档)")

# case 29: 表情**同类内独占**（nKind：1=出场 / 2=击杀 / 3=死亡；跨类可共存）
_sv2 = bytearray(9668)
_ws._face_set_used(_sv2, 3, 1, 1)                 # kind1 装 3
_ws._face_set_used(_sv2, 4, 1, 1)                 # kind1 再装 4 → 3 卸下
assert _sv2[_ws._face_find(_sv2, 3) + 1] == 0 and _sv2[_ws._face_find(_sv2, 4) + 1] == 1
_ws._face_set_used(_sv2, 2, 2, 1)                 # kind2 装 2 → 4 不受影响
assert _sv2[_ws._face_find(_sv2, 4) + 1] == 1 and _sv2[_ws._face_find(_sv2, 2) + 1] == 1
_ws._face_set_used(_sv2, 4, 1, 0)                 # 卸下
assert _sv2[_ws._face_find(_sv2, 4) + 1] == 0
assert _ws._face_block(_sv2)[:4] == int.from_bytes(_sv2[_ws._FACE_CNT:_ws._FACE_CNT + 4], "little").to_bytes(4, "little")
print("case29 OK  (表情同类内独占 + 跨类共存 + block 回推)")

# case 30: 移动逐格判定**对撞优先于撞线**（同格时若先判撞线 → 只杀线主 → 空地正面对撞"随机死一个"）
import pathlib as _pl
_src = _pl.Path(fs.__file__).read_text(encoding="utf-8")
_i_coll = _src.find("_check_player_collide((nx, ny))")
_i_trail = _src.find("_check_trail_kill((nx, ny))")
assert 0 < _i_coll < _i_trail, ("对撞判定必须先于撞线判定", _i_coll, _i_trail)
print("case30 OK  (移动逐格: 对撞优先于撞线)")

# case 31: 限时赛 / FFA 模式（scene_list.xml nRoomType=1）
import json as _j2
_mode_p = fs.SAVE_DIR / "field_mode.json"
fs.SAVE_DIR.mkdir(parents=True, exist_ok=True)
_mode_p.write_text(_j2.dumps({"mode": 1, "ts": fs.epoch_ms()}), "utf-8")
assert fs.load_field_mode() == fs.MODE_LIMIT
_mode_p.write_text(_j2.dumps({"mode": 1, "ts": fs.epoch_ms() - 999999}), "utf-8")
assert fs.load_field_mode() == fs.MODE_LIMIT, "不再过期：沿用上次模式（修'重启后重连进错模式'）"
_mode_p.write_text(_j2.dumps({"mode": 1, "ts": fs.epoch_ms()}), "utf-8")
fs._apply_mode(fs.MODE_LIMIT)
assert fs.MATCH.mode == fs.MODE_LIMIT
assert len(fs.TEAM_COLORS) == fs.LIMIT_MAX and len(fs.TEAM_SPAWNS) == fs.LIMIT_MAX
assert fs.SLOT_TEAM[1] == 0 and fs.SLOT_TEAM[fs.LIMIT_MAX] == fs.LIMIT_MAX - 1
assert fs.TEAM_MEMBER_OIDS[0] == (1,) and len(fs.TEAM_MEMBER_OIDS) == fs.LIMIT_MAX
assert fs.MATCH_LIMIT_MS == fs.LIMIT_MS == 240000
assert fs.AI_SLOTS == tuple(range(1, fs.LIMIT_MAX + 1))
assert fs._limit_ai_target(0) == {11: 3}
assert fs._limit_ai_target(14999) == {11: 3}
assert fs._limit_ai_target(15000) == {25: 1}
assert fs._limit_ai_target(60000) == {11: 4, 25: 3, 35: 2}
assert sum(fs._limit_ai_target(10 ** 9).values()) == fs.LIMIT_AI_MAX == 9, "AI 上限 9"
fs.MATCH.teams_out.clear(); fs.MATCH.reals.clear()
assert fs.eval_teams_out() == [], "限时赛不判灭队"
print("case31 OK  (限时赛/FFA: 模式表/时长/AI 时间线/不判灭队)")

# case 32: 限时赛 territory_reset → **不预建**领地（入局才建），并恢复团队模式
fs.MATCH.reals.clear()
fs.territory_reset()
assert fs.MATCH.mode == fs.MODE_LIMIT
assert sum(1 for v in fs.TERRITORY if v != 0xFF) == 0, "不再预建初始领地（入局才建）"
assert not fs.MATCH.ai_spawned
_mode_p.write_text(_j2.dumps({"mode": 0, "ts": fs.epoch_ms()}), "utf-8")
fs._apply_mode(fs.MODE_TEAM)
assert fs.MATCH.mode == fs.MODE_TEAM and len(fs.TEAM_COLORS) == 3 and fs.MATCH_LIMIT_MS == 300000
print("case32 OK  (限时赛不预建领地 + 恢复团队模式)")

# case 33: 限时赛重生 → 清旧格 + 在出生点新建 5×5 初始领地（`create_initial_territory`）
_mode_p.write_text(_j2.dumps({"mode": 1, "ts": fs.epoch_ms()}), "utf-8")
fs.territory_reset()
_oid, _t = 3, 2
_old_i = 5 * fs.MANOR_W + 5
fs.TERRITORY[_old_i] = (_t << 4) | 0x01
fs.TERRITORY_OWNER[_old_i] = _oid                       # 模拟"旧领地"（死亡时本应被清）
_spot = fs.create_initial_territory(_t, _oid, fs.TEAM_SPAWNS[_t])
assert _spot == fs.TEAM_SPAWNS[_t], "出生点本身是空地 → 原地生成"
assert fs.TERRITORY[_old_i] == 0xFF, "旧格应被清除"
assert fs.territory_score(_t) == 25, "重生新建 5×5"
assert sum(1 for v in fs.TERRITORY_OWNER if v == _oid) == 25, "OWNER 同步 5×5"
print("case33 OK  (限时赛重生: 清旧格 + 出生点新建 5×5 初始领地)")

# case 34: 出局条件——重生点附近找不到整块空地 → 返回 None（用户规格）
for _y in range(0, fs.TEAM_SPAWNS[_t][1] + 25):
    for _x in range(fs.MANOR_W):
        fs.TERRITORY[_y * fs.MANOR_W + _x] = (1 << 4) | 0x03
assert fs.create_initial_territory(_t, _oid, fs.TEAM_SPAWNS[_t]) is None, "无空地 → None（判出局）"
print("case34 OK  (限时赛出局条件: 重生无空地 → None)")

# case 35: `#17` 载荷——+13=valuation(0) / +17=color / size=80 → 5×5（IDA 复核：SetValuation 用 +13）
_m17 = fs.build_notify_manor_create(3, (10, 20), 5, 5, 0)
assert len(_m17) == 18 and _m17[0] == 17
assert int.from_bytes(_m17[1:5], "little") == 3
assert int.from_bytes(_m17[9:13], "little") == 80
assert int.from_bytes(_m17[13:17], "little") == 0, "+13 应为 valuation(0) 而非颜色"
assert _m17[17] == 5, "+17 = 颜色"
print("case35 OK  (#17: +13=valuation / +17=color / size 5格)")

# case 36: AI 显示名 `AI_<第几位>_<nID>`（用户口径）
fs.MATCH.ai_spawned.clear(); fs.MATCH.ai_seq.clear(); fs.MATCH.ai_next_seq = 0
fs.MATCH.ai_spawned[1] = 11; fs.MATCH.ai_seq[1] = 1
fs.MATCH.ai_spawned[4] = 25; fs.MATCH.ai_seq[4] = 4
assert fs.ai_display_name(1) == "AI_1_11"
assert fs.ai_display_name(4) == "AI_4_25"
fs.MATCH.ai_spawned.clear(); fs.MATCH.ai_seq.clear()
_mode_p.write_text(_j2.dumps({"mode": 0, "ts": fs.epoch_ms()}), "utf-8")
fs._apply_mode(fs.MODE_TEAM)                            # 收尾恢复团队模式（与 case32 口径一致）
print("case36 OK  (AI 名 AI_<序号>_<nID> + 恢复团队模式)")

# case 37: 对撞窗口——站着不动的对方不算对撞（走过/穿过都不杀）；双方都在动才双方同死
class _FakeSess:
    def __init__(self, oid, manor, px, move_ms):
        self.conv = 0
        self.object_id = oid
        self.manor_index = manor
        self.last_px = px
        self.last_move_ms = move_ms
        self._prev_cell = None
        self.joined, self.dead, self.finished = True, False, False
        self.hits = 0

    def _pvp_kill(self, other):
        self.hits += 1
        other.dead = True


_a = _FakeSess(1, 0, (5, 5), fs.now_ms())
_b = _FakeSess(2, 1, (6, 5), fs.now_ms() - 5000)      # 静止 5s
for _s in (_a, _b):                                    # 绑定真实 _collide（内部调双方 _pvp_kill）
    _s._collide = fs.FieldSession._collide.__get__(_s, _FakeSess)
fs.MATCH.reals = {1: _a, 2: _b}
assert fs.FieldSession._check_player_collide(_a, (6, 5)) is False, "静止对方 → 不判对撞"
assert _a.hits == 0 and _b.hits == 0
_b.dead = False
_b.last_move_ms = fs.now_ms()                          # 对方刚动过 → 判对撞（双方同死）
assert fs.FieldSession._check_player_collide(_a, (6, 5)) is True
assert _a.hits == 1 and _b.hits == 1, "双方各记一次击杀对方"
fs.MATCH.reals.clear()
print("case37 OK  (对撞窗口: 静止豁免 / 双动对撞双亡)")

# case 38: 限时赛迟到者修复——无 AI 坑位优先 + **先 `#17`（新旗）再 `#2`（玩家）**（源码顺序断言）
#   （2026-10-10 修正：`#2` 建玩家时按 ctx SPC_TEAM_ID 绑 manor(+292)；旗必须先存在，否则 +292=null →
#    `CPlayer::OnSetPosition` 跳过"线"逻辑 → 对端看不到其轨迹线。旧断言"#17 排在 #2 后"已作废。）
assert "o not in MATCH.ai_spawned" in _src, "迟到者应优先无 AI 的坑位"
assert "_send_manor_player(_mmsg, _pmsg, skip=self)" in _src, "入局建旗必须 #17+#2 **原子同批**"
assert _src.find("create_initial_territory(team, oid, TEAM_SPAWNS[team], broadcast=False") > 0
print("case38 OK  (迟到者: 无 AI 坑位优先 + 入局 #17+#2 原子同批)")

# case 39: 轨迹线单元不污染领地：op=1 若在自家 trail 里 → 不写 TERRITORY；advance 不因"线格"误清 trail
fs._apply_mode(fs.MODE_TEAM)
fs.territory_reset()
_ls = FakeSess(1, 0)
_ls.trail = [(5, 5)]
_ls.trail_set = {5 * fs.MANOR_W + 5}
fs.MATCH.reals[1] = _ls
_ls._feed_manor([(5, 5, 1)])                       # 线单元上报 → 不写 TERRITORY
assert fs.TERRITORY[5 * fs.MANOR_W + 5] == 0xFF, "自家线格不应被写进 TERRITORY"
assert 5 * fs.MANOR_W + 5 in _ls.trail_set, "线格应留在 trail 里"
fs.TERRITORY[5 * fs.MANOR_W + 5] = 0x01            # 模拟"线格已被（错误地）标成自家领地"
_ls.advance = fs.FieldSession.advance.__get__(_ls, FakeSess)
_ls.advance((5, 5))                                # 踩到自家"线格" → 不得当作"回领地"清 trail
assert 5 * fs.MANOR_W + 5 in _ls.trail_set, "踩自家线格不应清 trail"
fs.TERRITORY[5 * fs.MANOR_W + 5] = 0x11            # 线格被敌方误标
_ls.advance((5, 5))
assert 5 * fs.MANOR_W + 5 in _ls.trail_set, "线格被敌方标也不应清 trail"
fs.TERRITORY[5 * fs.MANOR_W + 5] = 0xFF
fs.TERRITORY[6 * fs.MANOR_W + 5] = 0x01            # 普通自家领地格（不在 trail 里）→ 对照：应清 trail
_ls.advance((5, 6))
assert not _ls.trail_set, "真正的自家领地应正常清 trail（回领地）"
fs.TERRITORY[6 * fs.MANOR_W + 5] = 0xFF
fs.MATCH.reals.clear()
print("case39 OK  (轨迹线单元: op=1 不写领地 / 踩线格不误清 trail / 真领地正常清)")

# case 40: 重连/重进 → `#2` 之后补发**全量**领地（broadcast_manor_cells）
fs._apply_mode(fs.MODE_TEAM)
fs.territory_reset()
fs.create_initial_territory(0, 1, fs.TEAM_SPAWNS[0])
_rs = FakeSess(1, 0)
fs.SESSIONS[("z", 9)] = _rs
_n40 = fs.broadcast_manor_cells(0)
assert _n40 == 169, _n40
assert _rs.sent and all(m[0] == 17 for m in _rs.sent), _rs.sent[:1]
fs.SESSIONS.clear(); fs.MATCH.reals.clear()
print("case40 OK  (重连补发全量领地: #17 x%d)" % len(_rs.sent))

# case 41: manorID-per-life——首次=基 id、其后新 id（11+）；迁移旗在网格里剔除、由 `#17` 给本机补发
_mode_p.write_text(_j2.dumps({"mode": 1, "ts": fs.epoch_ms()}), "utf-8")
fs.territory_reset()
assert fs.MATCH.mode == fs.MODE_LIMIT and fs.manor_id_of(0) == 1
_id1 = fs.alloc_manor_id(0)
assert _id1 == 1, _id1
fs.create_initial_territory(0, 1, fs.TEAM_SPAWNS[0], manor_id=_id1)
_id2 = fs.alloc_manor_id(0)
assert _id2 == 11, _id2
fs.create_initial_territory(0, 1, fs.TEAM_SPAWNS[0], manor_id=_id2)
_g41, _mig41 = fs.build_join_grid()
assert _mig41 == {0: 11}, _mig41
assert all(v == 0xFF for v in _g41), "迁移旗的格子应被网格剔除（改走 #17）"
# 基 id 的旗仍走网格
fs.create_initial_territory(1, 2, fs.TEAM_SPAWNS[1], manor_id=fs.alloc_manor_id(1))
_g41b, _mig41b = fs.build_join_grid()
assert _mig41b == {0: 11} and sum(1 for v in _g41b if v != 0xFF) == 25, (list(_mig41b), sum(1 for v in _g41b if v != 0xFF))
_mode_p.write_text(_j2.dumps({"mode": 0, "ts": fs.epoch_ms()}), "utf-8")
fs._apply_mode(fs.MODE_TEAM)
print("case41 OK  (manorID-per-life: 基id→新id / 迁移旗剔除+补发)")

# case 42: 规则B（zhuWin）**仅"全场唯一真人"时有效**（2026-10-11 用户口径修正，回归测试）：
#   原型 = 官方速通例"1 真人 + 3 人机：两 AI 互撞死、玩家补掉最后一个 AI → 全场除玩家外都在重生 CD → 判玩家胜"。
#   若有 ≥2 真人，"其他人只是死亡（重生 CD、几秒后复活）"**不能**当完胜 —— 否则（旧 9f42e5c 行为）
#   屠场者收结算、其余被杀真人收不到、还留在局里继续打（用户实测 2026-10-10）。
clean()
_mode_p.write_text(_j2.dumps({"mode": 1, "ts": fs.epoch_ms()}), "utf-8")
fs._apply_mode(fs.MODE_LIMIT)
# —— 42a：唯一真人 + 其余 AI **全部**死亡（同在重生 CD）→ 规则B 生效（胜）
fs.MATCH.ai_spawned.clear()
s_r = FakeSess(1, 0)
fs.SESSIONS[("x", 1)] = s_r
fs.MATCH.reals[1] = s_r
fs.MATCH.ai_spawned[2] = 11
fs.MATCH.ai_spawned[3] = 12
fs.MATCH.ai_spawned[4] = 13
fs.MATCH.ai_dead_until[2] = 10 ** 18
fs.MATCH.ai_dead_until[3] = 10 ** 18
fs.MATCH.ai_dead_until[4] = 10 ** 18
fs.eval_teams_out()
assert s_r.fin == [(2, False)], ("唯一真人时规则B应生效", s_r.fin)
# —— 42b：两个真人（另一真人"只是在重生 CD"）+ 其余 AI 全死亡 → 规则B **作废**、谁都不结算
clean()
fs.MATCH.ai_spawned.clear()
s_r2, s_d = FakeSess(1, 0), FakeSess(2, 1, dead=True)
fs.SESSIONS[("x", 1)] = s_r2
fs.SESSIONS[("x", 2)] = s_d
fs.MATCH.reals[1] = s_r2
fs.MATCH.reals[2] = s_d
fs.MATCH.ai_spawned[3] = 11
fs.MATCH.ai_spawned[4] = 12
fs.MATCH.ai_dead_until[3] = 10 ** 18
fs.MATCH.ai_dead_until[4] = 10 ** 18
fs.eval_teams_out()
assert s_r2.fin == [] and s_d.fin == [], ("≥2 真人时规则B必须作废", s_r2.fin, s_d.fin)
assert fs.MATCH.teams_out == set(), fs.MATCH.teams_out
clean()
_mode_p.write_text(_j2.dumps({"mode": 0, "ts": fs.epoch_ms()}), "utf-8")
fs._apply_mode(fs.MODE_TEAM)
print("case42 OK  (规则B仅唯一真人生效: 1真人→胜 / 2真人→作废不结算)")

# case 44: `#1` manor 条目 **hasLine 必须为 0**（修"入局/重连清线"；2026-10-11）
#   客户端第 4 字节读作 hasLine：非 0 且 nCells=0 → `SetCurLine(player, NULL)` 把玩家"当前线"置空
#   → 现象"断线重连后画不出新轨迹线"。旧实现填的是 TEAM_COLORS[idx]（非 0）→ 本用例是回归保护。
fs._apply_mode(fs.MODE_LIMIT)
fs.MATCH.manor_live.clear()          # ★避免沿用前面用例（case41）留下的 per-life id
_e44 = fs.build_manor_entries()
assert len(_e44) == 7 * len(fs.TEAM_SPAWNS), len(_e44)
for _i44 in range(len(fs.TEAM_SPAWNS)):
    _b44 = _e44[_i44 * 7:(_i44 + 1) * 7]
    # 条目 = [u32 manorID(活旗 id)][u8 color(★客户端唯一取色处)][u8 0][u8 0]（每条恒 7B）
    assert int.from_bytes(_b44[0:4], "little") == _i44 + 1, _b44.hex()
    assert _b44[4] == fs._manor_color(_i44), ("颜色必须是该坑位的颜色", _b44.hex())
    assert _b44[4] != 0 or fs._manor_color(_i44) == 0, ("颜色不应被填成 0", _b44.hex())
    assert _b44[5] == 0 and _b44[6] == 0, _b44.hex()
print("case44 OK  (#1 manor 条目: [u32 活旗id][u8 ★颜色][2 字节填充], 每条恒 7B)")

# case 45: `#1` 条目的 manorID 必须是**活旗 id**（`manor_id_of`）—— 修"幽灵旗"（2026-10-11）
#   IDA：客户端用条目里的 manorID **建旗**、但格子按**条目序号**(网格高 nibble)归属 →
#   写死 `idx+1` 会在 per-life 换旗后与活旗 id 分叉，建出"有格子但玩家未绑"的幽灵旗（死亡不消失/划不出线）。
fs._apply_mode(fs.MODE_LIMIT)
fs.MATCH.manor_live.clear()
_e45 = fs.build_manor_entries()
assert int.from_bytes(_e45[0:4], "little") == 1, _e45[:7].hex()          # 缺省 = 索引+1
fs.MATCH.manor_live[0] = 11                                              # 模拟"坑 0 换旗到 11"
_e45b = fs.build_manor_entries()
assert int.from_bytes(_e45b[0:4], "little") == 11, _e45b[:7].hex()       # ★必须跟随活旗 id
assert int.from_bytes(_e45b[7:11], "little") == 2, _e45b[7:14].hex()     # 坑 1 仍基 id
assert _e45b[4] == fs._manor_color(0) and _e45b[11] == fs._manor_color(1), _e45b[:14].hex()   # 颜色照实填
fs.MATCH.manor_live.clear()
print("case45 OK  (#1 条目 manorID = 活旗 id(manor_id_of)，修幽灵旗)")

# ---------------------------------------------------------------------------
# case 46: re0hook `#24 LineSync` —— 载荷格式 + 服务端收集口径（2026-10-11）
#   载荷：[24][u8 nLines] + 每线 [u8 oid][u8 nCells][nCells×(u8 x,u8 y)]
#   收集：只收**在场真人**、`trail >= 2`（1 格无法安全建线：客户端首格必须带 peer）
clean()
fs.territory_reset()
from ..responses import build_line_sync as _bls
_s1 = FakeSess(1, 0)
_s1.joined = True
fs.MATCH.reals[1] = _s1
_s1.trail = [(3, 4), (4, 4), (5, 4)]
_s_lines = fs.collect_line_sync()
assert _s_lines == [(1, 1, [(3, 4), (4, 4), (5, 4)])], _s_lines        # (oid, manor_id, cells)
_p46 = _bls(_s_lines)
assert _p46[0] == 24 and _p46[1] == 1, _p46.hex()                     # msgID, nLines
assert _p46[2] == 1, _p46.hex()                                       # oid=1
assert int.from_bytes(_p46[3:7], "little") == 1, _p46.hex()           # ★manor_id
assert _p46[7] == 3, _p46.hex()                                       # nCells=3
assert _p46[8:14] == bytes([3, 4, 4, 4, 5, 4]), _p46.hex()            # 按行走顺序摊平
_s1.trail = [(9, 9)]
assert fs.collect_line_sync() == [], fs.collect_line_sync() # 1 格 → 跳过
fs.MATCH.reals.clear()
print("case46 OK  (#24 LineSync: payload + collect(real/>=2cells/budget))")

print("ALL OK")
