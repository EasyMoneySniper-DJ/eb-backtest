// 能量块轻量事件驱动回测内核（C++17，ctypes C ABI）
// 与 event_engine.py 的纯 Python 参考实现逐字段同口径：
// 全局时间顺序合并 24 时点 tick → 更新 snapshot → 逐时点 V1 规则判定 → 即时撮合。
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>

extern "C" {

struct EbbtTrade {
    int32_t slot;      // 0..23
    int32_t action;    // 1 buy, 2 sell
    int32_t rule;      // 1..8
    double ts;
    double exec_px;
    double amount;
    double position_before;
    double position_after;
    double total_before;
    double total_after;
    double load;
    double base;
    double da_pred;
    double actual_da;   // NaN if missing
    double ask1;
    double bid1;
    double edge_vs_da;
    double edge_vs_actual; // NaN if actual missing
};

int ebbt_core_version() { return 10015; }
int ebbt_trade_size() { return (int)sizeof(EbbtTrade); }

static inline double floor1(double v) {
    if (!(v > 0.0)) return 0.0;
    return std::floor(v * 10.0 + 1e-6) / 10.0;
}

int ebbt_run_v1_session(
    int32_t n_events,
    const double* ts,
    const int32_t* slot_arr,
    const double* ask_arr,
    const double* bid_arr,
    const double* ask_vol_arr,
    const double* bid_vol_arr,
    const double* buy_limit_arr,
    const double* sell_limit_arr,
    const double* bid_eff_arr,
    const int32_t* trade_role_arr,
    const double* load24,
    const double* base24,
    const double* prior24,
    const double* prior_r1_used,     // 同一标的日此前场次各时点 R1 累计买入量（T1+T2 封顶30）
    const double* da_pred,
    const double* actual_da,
    const int32_t* advice,
    const int32_t* disabled_rules,   // length 9
    const int32_t* neutral_skip,     // length 24
    const int32_t* r5_skip,          // length 24
    int32_t skip_trade_mask,         // 24 位时段开关（1<<(tc-1)）；全规则屏蔽
    const double* prior_role_vol,    // length 2 [role1, role2]
    double eligible_from_ts,
    double end_ts,
    double r5_threshold,
    double r7_bid_discount,
    double strong_buy_amount,
    double order_gap_sec,
    double max_spread_abs,
    double max_spread_pct,
    int32_t depth_cap,
    int32_t allow_refill,
    int32_t max_trades,
    EbbtTrade* out_trades
) {
    const double EPS = 1e-9;
    bool has[24] = {false};
    double snap_ask[24] = {0}, snap_bid[24] = {0};
    double snap_ask_qty[24] = {0}, snap_bid_qty[24] = {0};
    double snap_buy_limit[24] = {0}, snap_sell_limit[24] = {0};
    double snap_bid_eff[24] = {0};
    int32_t snap_role[24] = {0};
    double positions[24];
    int32_t slot_dir[24] = {0};
    bool slot_traded[24] = {false};
    double slot_r1_used[24];
    double current_used[2] = {0, 0};
    double prior[2] = {prior_role_vol[0], prior_role_vol[1]};
    bool prior_has = prior[0] > EPS || prior[1] > EPS;
    bool prior_dir[2] = {prior[0] > EPS, prior[1] > EPS};
    double prior_total = prior[0] + prior[1];
    bool last_valid = false;
    double last_order_ts = 0.0;
    int out_n = 0;

    for (int s = 0; s < 24; ++s) {
        positions[s] = prior24[s];
        slot_r1_used[s] = prior_r1_used[s];
    }
    if (n_events <= 0) return 0;

    for (int ev = 0; ev < n_events; ++ev) {
        double ts_ev = ts[ev];
        int s = slot_arr[ev];
        if (s < 0 || s >= 24) continue;
        // DataFeed：更新该时点快照（即便该 tick 处于冷却/窗口外，也作为后续当前快照）
        snap_ask[s] = ask_arr[ev];
        snap_bid[s] = bid_arr[ev];
        snap_ask_qty[s] = ask_vol_arr[ev];
        snap_bid_qty[s] = bid_vol_arr[ev];
        snap_buy_limit[s] = buy_limit_arr[ev];
        snap_sell_limit[s] = sell_limit_arr[ev];
        snap_bid_eff[s] = bid_eff_arr[ev];
        snap_role[s] = trade_role_arr[ev];
        has[s] = true;

        if (ts_ev < eligible_from_ts - EPS) continue;
        if (ts_ev > end_ts + EPS) break;
        if (last_valid && ts_ev - last_order_ts < order_gap_sec - 0.05) continue;

        bool filled_this_event = false;
        for (int tc = 0; tc < 24 && !filled_this_event; ++tc) {
            if (!has[tc]) continue;
            if (skip_trade_mask & (1 << tc)) continue;
            if (!allow_refill && slot_traded[tc]) continue;
            double load = load24[tc];
            double base = base24[tc];
            if (!(load > EPS)) continue;
            double ask1 = snap_ask[tc];
            double bid1 = snap_bid[tc];
            if (!(ask1 > 0.0 && bid1 > 0.0)) continue;
            double mid = 0.5 * (ask1 + bid1);
            double spread_limit = max_spread_abs;
            if (max_spread_pct > 0.0) {
                double pct_limit = mid * max_spread_pct;
                if (pct_limit > spread_limit) spread_limit = pct_limit;
            }
            if (spread_limit > 0.0 && (ask1 - bid1) > spread_limit + EPS) continue;
            if (snap_bid_eff[tc] <= 0.0) continue;
            double da = da_pred[tc];
            if (std::isnan(da)) continue;
            double total = base + positions[tc];
            int adv = advice[tc];
            int action = 0;
            int rule = 0;
            double raw = 0.0;
            double price = 0.0;

            if (adv == 1) {
                double spread = ask1 - da;
                double r5_spread = bid1 - da;
                if (r5_spread >= r5_threshold - EPS && !r5_skip[tc]) {
                    double target = 0.5 * load;
                    if (total > target + EPS) {
                        action = 2; rule = 5; raw = total - target; price = bid1;
                    }
                } else if (spread <= -20.0 + EPS) {
                    double r1_rem = strong_buy_amount - slot_r1_used[tc];
                    if (r1_rem < 0.0) r1_rem = 0.0;
                    if (r1_rem > EPS) {
                        action = 1; rule = 1; raw = r1_rem; price = ask1;
                    }
                } else if (spread <= -5.0 + EPS) {
                    double target = 1.2 * load;
                    if (total < target - EPS) {
                        action = 1; rule = 2; raw = target - total; price = ask1;
                    }
                }
            } else if (adv == 2) {
                double spread = bid1 - da;
                double r5_spread = ask1 - da;
                if (r5_spread <= -r5_threshold + EPS && !r5_skip[tc]) {
                    double target = 0.8 * load;
                    if (total < target - EPS) {
                        action = 1; rule = 5; raw = target - total; price = ask1;
                    }
                } else if (spread >= 20.0 - EPS) {
                    double target = 0.3 * load;
                    if (total > target + EPS) {
                        action = 2; rule = 3; raw = total - target; price = bid1;
                    }
                } else if (spread >= 5.0 - EPS) {
                    double target = 0.4 * load;
                    if (total > target + EPS) {
                        action = 2; rule = 4; raw = total - target; price = bid1;
                    }
                }
            } else {
                if (neutral_skip[tc]) continue;
                double cheap = da - ask1;
                double expensive = bid1 - da;
                double need_disc = r7_bid_discount > EPS ? r7_bid_discount : EPS;
                if (ask1 <= da + EPS && (da - bid1) >= need_disc - EPS
                        && cheap >= 5.0 - EPS) {
                    double ratio = 0.7;
                    if (cheap >= 20.0 - EPS) ratio = 1.2;
                    else if (cheap >= 10.0 - EPS) ratio = 0.9;
                    double target = ratio * load;
                    if (total < target - EPS) {
                        action = 1; rule = 7; raw = target - total; price = ask1;
                    }
                } else if (bid1 >= da - EPS && ask1 > da + EPS && expensive >= 5.0 - EPS) {
                    double ratio = 0.6;
                    if (expensive >= 20.0 - EPS) ratio = 0.25;
                    else if (expensive >= 10.0 - EPS) ratio = 0.4;
                    double target = ratio * load;
                    if (total > target + EPS) {
                        action = 2; rule = 8; raw = total - target; price = bid1;
                    }
                }
            }
            if (action == 0 || raw <= 0.0) continue;
            if (disabled_rules[rule]) continue;
            int role = action == 1 ? 1 : 2;
            if (slot_dir[tc] != 0 && slot_dir[tc] != role) continue;
            if (prior_has && !prior_dir[role - 1]) {
                double remaining = prior_total - current_used[role - 1];
                if (remaining < 0.0) remaining = 0.0;
                if (remaining < 0.1 - EPS) continue;
                if (raw > remaining) raw = remaining;
            }
            if (snap_role[tc] != 0 && snap_role[tc] != role) continue;
            double amount = 0.0;
            if (action == 1) {
                double aq = depth_cap ? snap_ask_qty[tc] : 1e18;
                double bl = depth_cap ? snap_buy_limit[tc] : 1e18;
                if (depth_cap && (aq <= 0.0 || bl <= 0.0)) continue;
                double m = raw;
                if (aq < m) m = aq;
                if (bl < m) m = bl;
                amount = floor1(m);
            } else {
                double bq = depth_cap ? snap_bid_qty[tc] : 1e18;
                double sl = depth_cap ? snap_sell_limit[tc] : 1e18;
                if (depth_cap && (bq <= 0.0 || sl <= 0.0)) continue;
                double m = raw;
                if (bq < m) m = bq;
                if (sl < m) m = sl;
                amount = floor1(m);
            }
            if (amount < 0.1 - EPS) continue;
            if (out_n >= max_trades) return -2;

            double before = positions[tc];
            double total_before = base + before;
            double after = action == 1 ? before + amount : before - amount;
            positions[tc] = after;
            double total_after = base + after;
            double px = price;
            double edge_da = action == 1 ? (da - px) * amount : (px - da) * amount;
            double actual = actual_da[tc];
            double actual_val = std::isnan(actual) ? std::numeric_limits<double>::quiet_NaN() : actual;
            double edge_act = std::isnan(actual) ? std::numeric_limits<double>::quiet_NaN()
                               : (action == 1 ? (actual - px) * amount : (px - actual) * amount);
            current_used[role - 1] += amount;
            if (rule == 1 && action == 1) slot_r1_used[tc] += amount;
            slot_dir[tc] = role;
            slot_traded[tc] = true;
            last_order_ts = ts_ev;
            last_valid = true;

            EbbtTrade &tr = out_trades[out_n++];
            tr.slot = tc;
            tr.action = action;
            tr.rule = rule;
            tr.ts = ts_ev;
            tr.exec_px = px;
            tr.amount = amount;
            tr.position_before = before;
            tr.position_after = after;
            tr.total_before = total_before;
            tr.total_after = total_after;
            tr.load = load;
            tr.base = base;
            tr.da_pred = da;
            tr.actual_da = actual_val;
            tr.ask1 = ask1;
            tr.bid1 = bid1;
            tr.edge_vs_da = edge_da;
            tr.edge_vs_actual = edge_act;
            filled_this_event = true;
        }
    }
    return out_n;
}

}  // extern "C"
