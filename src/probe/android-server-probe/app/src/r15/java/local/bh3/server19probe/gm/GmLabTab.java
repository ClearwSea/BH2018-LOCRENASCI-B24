package local.bh3.server19probe.gm;

import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;

final class GmLabTab {
    private static final String[] FIELDS = {"model", "ai", "hp", "life", "shield"};
    private static final String[] TITLES = {"模型", "攻击", "血量倍率", "生命", "护盾"};
    private static final String[][] LABELS = {
        {"异能（UL_020）", "机械（RO_020）", "生物（DG_010）"}, {"关闭", "开启"},
        {"1 倍", "2 倍", "5 倍", "10 倍", "20 倍", "50 倍", "100 倍", "200 倍", "500 倍", "1000 倍"},
        {"普通", "无敌"}, {"无盾", "精英护盾"}
    };
    private static final Object[][] VALUES = {
        {"UlyssesFast", "RobotAssistant", "DeadWalker"}, {false, true}, {100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000, 100000},
        {"normal", "true"}, {"none", "normal"}
    };
    private static final int MAX_SYNC_POLLS = 12;

    final LinearLayout view;
    private final GmUi ui;
    private final GmCommands commands;
    private final Runnable collapse;
    private final TextView status, enter, reset, sp;
    private final LinearLayout[] rows = new LinearLayout[FIELDS.length];
    private final TextView[] choices = new TextView[FIELDS.length];
    private final Runnable poll = this::pollState;
    private JSONObject state;
    private int polls;
    private boolean busy;

    GmLabTab(GmUi ui, GmCommands commands, Runnable collapse) {
        this.ui = ui;
        this.commands = commands;
        this.collapse = collapse;
        view = ui.row();
        ui.pad(view, 10);
        LinearLayout left = ui.card(12), right = ui.card(12);
        ui.weight(view, left, 1);
        ui.gap(view, 8);
        ui.weight(view, right, 1);
        ui.add(left, ui.title("虚拟训练场"), -1, 22);
        status = ui.label("", 11, GmUi.DIM);
        status.setMaxLines(2);
        ui.add(left, status, -1, 31);
        ui.spring(left);
        enter = ui.button("打开训练场", () -> send(GmCommands.command("battle_open")));
        reset = ui.button("重置木桩", () -> send(GmCommands.command("battle_reset")));
        sp = ui.button("补满全队 SP", () -> send(GmCommands.command("battle_fill_sp")));
        ui.add(left, reset, -1, 32);
        ui.add(left, sp, -1, 32);
        ui.gap(left, 8);
        ui.add(left, enter, -1, 32);

        ui.add(right, ui.title("木桩设置"), -1, 24);
        for (int i = 0; i < FIELDS.length; i++) {
            final int field = i;
            rows[i] = ui.row();
            ui.add(right, rows[i], -1, 34);
            ui.add(rows[i], ui.label(TITLES[i], 13, GmUi.TEXT), -2, -1);
            ui.spring(rows[i]);
            choices[i] = ui.choice(TITLES[i], LABELS[i], 0, index ->
                send(GmCommands.command("battle_set", FIELDS[field], VALUES[field][index])));
            ui.add(rows[i], choices[i], -2, 28);
        }
        render();
    }

    void refresh() {
        polls = 0;
        readState();
    }

    void bindState(JSONObject battle) {
        state = battle;
        render();
        schedulePoll();
    }

    void stopPolling() {
        view.removeCallbacks(poll);
    }

    private void pollState() {
        if (view.isShown()) {
            polls++;
            readState();
        }
    }

    private void readState() {
        commands.send(GmCommands.command("battle_state"),
            reply -> bindState(reply.optJSONObject("battle")),
            message -> {
                state = null;
                render();
                status.setText(message);
            });
    }

    private void send(JSONObject request) {
        if (busy) return;
        busy = true;
        render();
        commands.send(request, reply -> {
            busy = false;
            polls = 0;
            bindState(reply.optJSONObject("battle"));
            if ("battle_open".equals(request.optString("action"))) collapse.run();
        }, message -> {
            busy = false;
            render();
            ui.toast(message);
        });
    }

    private void schedulePoll() {
        stopPolling();
        if (state != null && polls < MAX_SYNC_POLLS &&
                (state.optBoolean("settings_pending") || state.optBoolean("sp_pending"))) {
            view.postDelayed(poll, 750);
        }
    }

    private boolean hasCapability(String capability) {
        JSONArray capabilities = state == null ? null : state.optJSONArray("capabilities");
        if (capabilities != null) {
            for (int i = 0; i < capabilities.length(); i++) {
                if (capability.equals(capabilities.optString(i))) return true;
            }
        }
        return false;
    }

    private void render() {
        boolean available = state != null && state.optBoolean("available");
        boolean active = available && state.optBoolean("active");
        boolean syncing = active && state.optBoolean("settings_pending");
        boolean syncingSp = active && state.optBoolean("sp_pending");
        JSONObject settings = available ? state.optJSONObject("settings") : null;
        for (int i = 0; i < FIELDS.length; i++) {
            boolean supported = hasCapability(FIELDS[i]);
            boolean fixedModel = available && "model".equals(FIELDS[i]) && !supported;
            rows[i].setVisibility(supported || fixedModel ? View.VISIBLE : View.GONE);
            ui.enabled(choices[i], supported && available && !busy && !syncing &&
                (!active || hasCapability("reset")));
            int selected = 0;
            if (settings != null) {
                Object value = settings.opt(FIELDS[i]);
                for (int j = 0; j < VALUES[i].length; j++) {
                    if (VALUES[i][j].equals(value)) selected = j;
                }
            }
            if (fixedModel) {
                choices[i].setText(LABELS[i][selected]);
                choices[i].setContentDescription(TITLES[i] + "，" + LABELS[i][selected]);
            }
            else ui.setChoice(choices[i], TITLES[i], LABELS[i][selected]);
        }
        reset.setVisibility(hasCapability("reset") ? View.VISIBLE : View.GONE);
        sp.setVisibility(hasCapability("sp") ? View.VISIBLE : View.GONE);
        ui.enabled(enter, available && !active && !busy);
        ui.enabled(reset, active && !syncing && !busy);
        ui.enabled(sp, active && !syncing && !syncingSp && !busy);
        String message;
        if (state == null) message = "正在读取训练场";
        else if (!available) message = "训练场资源读取失败";
        else if (syncing) message = polls >= MAX_SYNC_POLLS ? "木桩响应超时，请重新打开 GM" : "正在刷新木桩";
        else if (syncingSp) message = polls >= MAX_SYNC_POLLS ? "补充 SP 超时，请重新打开 GM" : "正在补充 SP";
        else if (active) message = "训练中";
        else if ("pending".equals(state.optString("status"))) message = "等待出击";
        else message = "";
        status.setText(message);
    }
}

