package local.bh3.server19probe.gm;

import android.app.AlertDialog;
import android.graphics.drawable.GradientDrawable;
import android.view.*;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.*;

final class GmBattleTab {
    final LinearLayout view;
    private final GmUi ui;
    private final GmData data;
    private final GmArtwork art;
    private final FrameLayout content;
    private final TextView[] tabs=new TextView[2];
    private final TextView locked;
    private final View abyss, arena;
    private int mode;
    private static final String[] BOSSES={"帕凡提","教父军团","卡莲","绯狱丸","RPC-6626","阿湿波","地藏御魂","被诅咒的英魂","影骑士·月轮","吼姆天王","贝纳勒斯","湮灭沉灵","姬麟•黑"};
    GmBattleTab(GmUi ui,GmData data,GmArtwork art) {
        this.ui=ui; this.data=data; this.art=art;
        view=ui.col(); ui.pad(view,10);
        LinearLayout bar=ui.row(); ui.add(view,bar,-1,26); ui.gap(view,8);
        tabs[0]=ui.button("深渊",()->select(0)); tabs[1]=ui.button("记忆战场",()->select(1));
        ui.add(bar,tabs[0],-2,25); ui.gap(bar,3); ui.add(bar,tabs[1],-2,25);
        content=new FrameLayout(ui.activity); ui.weight(view,content,1);
        abyss=abyss(); arena=new Arena().view;
        locked=ui.label("",14,GmUi.DIM); locked.setGravity(Gravity.CENTER);
        for(View v:new View[]{abyss,arena,locked}) content.addView(v,new FrameLayout.LayoutParams(-1,-1));
        data.observers.add(()->select(mode));
        select(0);
    }

    private void select(int index) {
        mode=index;
        boolean loaded=data.section("gameplay").has("effective_begin");
        abyss.setVisibility(loaded&&index==0?View.VISIBLE:View.GONE);
        arena.setVisibility(loaded&&index==1?View.VISIBLE:View.GONE);
        locked.setVisibility(loaded?View.GONE:View.VISIBLE);
        locked.setText("深渊与战场调整暂未开放");
        for(int i=0;i<tabs.length;i++) ui.style(tabs[i],i==index);
    }

    private View abyss() {
        LinearLayout columns=ui.row();
        LinearLayout fields=ui.card(8), rules=ui.card(8);
        ui.weight(columns,fields,1.15f); ui.gap(columns,8); ui.weight(columns,rules,1);
        ui.add(fields,ui.title("温度设置"),-1,20);
        LinearLayout modeRow=ui.row(); ui.add(fields,modeRow,-1,31);
        ui.add(modeRow,ui.label("温度模式",13,GmUi.TEXT),-2,-1); ui.gap(modeRow,8);
        long applied=-1;
        boolean[] manual={applied>=0};
        LinearLayout inputRow=ui.row();
        ui.add(inputRow,ui.label("温度",12,GmUi.TEXT),-2,-1); ui.gap(inputRow,8);
        EditText input=ui.input(Long.toString(applied>=0?applied:35000),"",true);
        input.setContentDescription("温度");
        ui.add(inputRow,input,80,25); ui.gap(inputRow,4);
        ui.add(inputRow,ui.label("℃",12,GmUi.DIM),-2,-1);
        TextView status=ui.title(temperatureLabel(applied)); ui.add(rules,status,-1,20);
        TextView explanation=ui.label("• 自动按段位起温，每期依据模拟通关率和耗时调整。\n"
            +"• 通关率高且耗时短时升温，通关率偏低或耗时偏长时降温。\n"
            +"• 手动按整千度向下取整，自动恢复浮动。战斗中不可改。",11,GmUi.DIM);
        explanation.setLineSpacing(ui.px(2),1); ui.add(rules,explanation,-1,-2); ui.spring(rules);
        TextView interaction=ui.button("深渊交互",()->{
            boolean peaceful="peace".equals(data.section("gameplay").optString("abyss_mode"));
            gameplay("abyss_mode",peaceful?"standard":"peace");
        });
        ui.add(rules,interaction,-1,28);
        TextView error=ui.label("",10,GmUi.RED); ui.add(rules,error,-1,17);
        TextView apply=ui.button("应用温度设置",()->{
            long temp=manual[0]?GmUi.integer(input,180000):-1;
            if(manual[0]&&temp<0) return;
            gameplay("temperature",temp<0?JSONObject.NULL:temp);
        });
        ui.style(apply,true); ui.add(rules,apply,-1,28);
        TextView[] quickButtons=new TextView[4];
        Runnable validate=()->{
            for(TextView quick:quickButtons) if(quick!=null) ui.enabled(quick,manual[0]);
            inputRow.setVisibility(manual[0]?View.VISIBLE:View.GONE);
            boolean valid=!manual[0]||GmUi.integer(input,180000)>=0;
            error.setText(valid?"":"输入 0–180000 的整数"); ui.enabled(apply,valid);
        };
        String[] modes={"自动模式","手动调整"};
        TextView choices=ui.choice("温度模式",modes,manual[0]?1:0,index->{manual[0]=index==1; validate.run();});
        ui.add(modeRow,choices,-2,29);
        ui.add(fields,inputRow,-1,28);
        int[] presets={35000,60000,100000,180000};
        String[] names={"基准","进阶","高温","极限"};
        for(int r=0;r<2;r++) {
            ui.gap(fields,4); LinearLayout row=ui.row(); ui.add(fields,row,-1,38);
            for(int c=0;c<2;c++) {
                if(c==1) ui.gap(row,4);
                int i=r*2+c;
                TextView quick=ui.button(String.format(Locale.US,"%,d℃\n%s",presets[i],names[i]),()->{
                    if(!manual[0]) return;
                    input.setText(Integer.toString(presets[i])); validate.run();
                });
                quickButtons[i]=quick;
                ui.weight(row,quick,1);
            }
        }
        data.observers.add(()->{
            interaction.setText("peace".equals(data.section("gameplay").optString("abyss_mode"))
                ?"和平 · 干扰道具禁用 · 切回标准":"标准模式 · 切换和平");
            long temp=data.section("gameplay").optLong("abyss_temperature",-1);
            manual[0]=temp>=0;
            status.setText(temperatureLabel(temp));
            ui.setChoice(choices,"温度模式",modes[manual[0]?1:0]);
            if(manual[0]) input.setText(Long.toString(temp));
            validate.run();
        });
        ui.watch(input,validate); validate.run();
        return columns;
    }

    private String temperatureLabel(long value) {
        return "当前生效 · "+(value<0?"自动模式":String.format(Locale.US,"%,d℃",value));
    }

    private final class Arena {
        final LinearLayout view;
        final BossCard[] cards=new BossCard[BOSSES.length], slots=new BossCard[3];
        final TextView count, current, next, apply, restore;
        final List<String> thisWeek=new ArrayList<>(), nextWeek=new ArrayList<>();
        final Map<String,Integer> bossIds=new HashMap<>();
        boolean entered, future, editable;

        Arena() {
            view=ui.row();
            LinearLayout candidates=ui.card(6), lineup=ui.card(6);
            ui.weight(view,candidates,68); ui.gap(view,8); ui.weight(view,lineup,32);
            LinearLayout bar=ui.row(); ui.add(candidates,bar,-1,31); ui.gap(candidates,4);
            current=ui.button("本周战场",()->{future=false; update();});
            next=ui.button("下周预约",()->{future=true; update();});
            ui.add(bar,current,-2,28); ui.add(bar,next,-2,28); ui.spring(bar);
            count=ui.label("",11,0xff6ce9b6); ui.add(bar,count,-2,22);
            for(int r=0;r<(BOSSES.length+2)/3;r++) {
                if(r>0) ui.gap(candidates,3);
                LinearLayout row=ui.row(); ui.weight(candidates,row,1);
                for(int c=0;c<3;c++) {
                    if(c>0) ui.gap(row,3);
                    int i=r*3+c;
                    if(i>=BOSSES.length) { ui.weight(row,ui.label("",11,GmUi.DIM),1); continue; }
                    cards[i]=new BossCard(()->toggle(BOSSES[i])); ui.weight(row,cards[i].view,1);
                }
            }
            ui.add(lineup,ui.title("已选阵容"),-1,21);
            for(int i=0;i<slots.length;i++) {
                int slot=i; ui.gap(lineup,3);
                slots[i]=new BossCard(()->{List<String> list=lineup(); if(slot<list.size()) toggle(list.get(slot));});
                ui.weight(lineup,slots[i].view,1);
            }
            ui.gap(lineup,3);
            apply=ui.button("",this::apply); ui.add(lineup,apply,-1,26);
            restore=ui.button("恢复默认轮换",()->gameplay("bosses",JSONObject.NULL));
            ui.add(lineup,restore,-1,25);
            data.observers.add(this::read);
            update();
        }

        void read() {
            JSONObject gameplay=data.section("gameplay");
            if(!gameplay.has("effective_begin")) return;
            bossIds.clear();
            for(JSONObject boss:GmData.objects(gameplay.optJSONArray("bosses")))
                bossIds.put(boss.optString("name"),boss.optInt("id"));
            JSONObject current=gameplay.optJSONObject("current_exboss");
            if(current!=null) {
                entered=current.optBoolean("entered");
                editable=current.optBoolean("available")&&!current.optBoolean("settled");
                load(thisWeek,current.optJSONArray("bosses"));
            }
            load(nextWeek,gameplay.optJSONArray("next_bosses"));
            update();
        }

        void load(List<String> lineup,JSONArray ids) {
            lineup.clear();
            if(ids==null) return;
            for(int i=0;i<ids.length();i++) {
                int id=ids.optInt(i);
                for(Map.Entry<String,Integer> entry:bossIds.entrySet())
                    if(entry.getValue()==id) lineup.add(entry.getKey());
            }
        }

        List<String> lineup() { return future?nextWeek:thisWeek; }

        void toggle(String boss) {
            if(!bossIds.containsKey(boss)||(!future&&(!editable||entered))) return;
            List<String> list=lineup();
            if(!list.remove(boss)) {
                if(list.size()>=3) { ui.toast("先移除一名首领"); return; }
                list.add(boss);
            }
            update();
        }

        void update() {
            List<String> list=lineup();
            ui.style(current,!future); ui.style(next,future);
            count.setText("已选 "+list.size()+"/3");
            for(int i=0;i<cards.length;i++) cards[i].bind(BOSSES[i],list.indexOf(BOSSES[i])+1,future||(editable&&!entered));
            for(int i=0;i<slots.length;i++) slots[i].bind(i<list.size()?list.get(i):"",0,
                (future||(editable&&!entered))&&i<list.size());
            restore.setVisibility(future?View.VISIBLE:View.GONE);
            boolean reset=!future&&entered;
            apply.setText(reset?"重置本周（自动备份）":"应用战场配置");
            ui.enabled(apply,(future||editable)&&(reset||list.size()==3)); ui.style(apply,!reset);
            if(reset) {
                apply.setTextColor(GmUi.RED); apply.setBackground(ui.shape(0xff302631,0xff984e56,7));
            }
        }

        void apply() {
            JSONArray bosses=new JSONArray();
            for(String name:lineup()) bosses.put(bossIds.get(name));
            if(future) { gameplay("bosses",bosses); return; }
            if(!editable) return;
            JSONObject current=data.section("gameplay").optJSONObject("current_exboss");
            if(current==null) return;
            JSONObject request=GmCommands.command("exboss_current","operation",entered?"reset":"replace",
                    "begin",current.optLong("begin"),"revision",current.opt("revision"),
                    "bosses",entered?JSONObject.NULL:bosses);
            if(entered) {
                new AlertDialog.Builder(ui.activity).setTitle("重置本周战场？")
                    .setMessage("会先备份存档，再清空本周战斗记录。")
                    .setNegativeButton("取消",null).setPositiveButton("备份并重置",
                        (dialog,button)->data.commands.send(request,reply->applied(reply,"已重置本周记忆战场"))).show();
            } else data.commands.send(request,reply->applied(reply,"已更新本周记忆战场阵容"));
        }
    }

    private void gameplay(String option,Object value) {
        JSONObject settings=data.section("gameplay");
        if(!settings.has("effective_begin")) return;
        data.commands.send(GmCommands.command("gameplay","option",option,"value",value,
                "effective_begin",settings.optLong("effective_begin")),
            reply->applied(reply,"abyss_mode".equals(option)
                ?("peace".equals(value)?"和平模式下保留干扰道具，禁止使用，不扣库存":"已切回标准模式，干扰道具恢复使用")
                :"temperature".equals(option)?"已应用深渊温度设置":"已设置下周记忆战场阵容"));
    }

    private void applied(JSONObject reply,String message) {
        data.accept(reply);
        ui.toast(message);
    }

    private final class BossCard {
        final FrameLayout view;
        final ImageView portrait;
        final TextView title, order;
        BossCard(Runnable action) {
            view=new FrameLayout(ui.activity); view.setClipToOutline(true);
            portrait=new ImageView(ui.activity); portrait.setScaleType(ImageView.ScaleType.CENTER_CROP);
            view.addView(portrait,new FrameLayout.LayoutParams(-1,-1));
            title=ui.label("",12,GmUi.TEXT); title.setGravity(Gravity.CENTER); ui.single(title);
            title.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,new int[]{0x00121a27,0xe6101825}));
            view.addView(title,new FrameLayout.LayoutParams(-1,ui.px(23),Gravity.BOTTOM));
            order=ui.label("",12,GmUi.INK); order.setGravity(Gravity.CENTER);
            order.setBackground(ui.shape(0xff51d6f5,0,12));
            FrameLayout.LayoutParams p=new FrameLayout.LayoutParams(ui.px(20),ui.px(20),Gravity.TOP|Gravity.END);
            p.setMargins(0,ui.px(5),ui.px(5),0); view.addView(order,p);
            view.setForeground(ui.shape(0,GmUi.BORDER,8)); view.setOnClickListener(v->action.run());
        }
        void bind(String boss,int position,boolean enabled) {
            view.setBackground(ui.shape(GmUi.FIELD,0,8));
            view.setForeground(ui.shape(0,position>0?0xff51d6f5:GmUi.BORDER,8));
            title.setText(boss.isEmpty()?"待选择":boss); view.setContentDescription(title.getText());
            art.bind(portrait,data.images.optString(boss),ui.px(160));
            order.setVisibility(position>0?View.VISIBLE:View.GONE); order.setText(Integer.toString(position));
            view.setEnabled(enabled); view.setClickable(enabled);
        }
    }
}

