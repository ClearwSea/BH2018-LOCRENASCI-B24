package local.bh3.server19probe.editor;

import android.view.*;
import android.widget.*;
import org.json.*;
import java.util.*;
import static local.bh3.server19probe.editor.Ui.*;
import static local.bh3.server19probe.editor.SaveModel.*;

final class Valkyries {
    final FrameLayout root;
    private final Editor e;
    private final Ui ui;
    private final SaveModel m;
    private final LinearLayout overview;
    private final ArtRows<JSONObject> rows;
    private final EditText search;
    private String group="全部";
    private View detail;
    private JSONObject selected;
    private final List<Runnable> detailUpdates=new ArrayList<>();
    private LinearLayout unlockedPanels;
    private TextView error;
    private int heart;

    Valkyries(Editor editor) {
        e=editor;ui=e.ui;m=e.model;
        root=new FrameLayout(e.activity);
        overview=e.content();
        root.addView(overview,new FrameLayout.LayoutParams(-1,-1));
        search=ui.input("","搜索女武神名称或角色系",false);
        overview.addView(search);
        ui.space(overview,12);
        HorizontalScrollView strip=new HorizontalScrollView(e.activity);
        strip.setHorizontalScrollBarEnabled(false);
        LinearLayout filters=ui.row();
        strip.addView(filters);
        LinkedHashSet<String> groups=new LinkedHashSet<>();
        groups.add(group);
        for(JSONObject row:m.avatars) groups.add(row.optString("group"));
        List<TextView> chips=new ArrayList<>();
        for(String name:groups) {
            TextView chip=ui.button(name,group.equals(name),()->{});
            chip.setOnClickListener(v->{
                group=name;
                for(TextView other:chips) ui.style(other,other==chip);
                filter();
            });
            filters.addView(chip);ui.space(filters,8);
            chips.add(chip);
        }
        overview.addView(strip);
        ui.space(overview,10);
        rows=new ArtRows<>(e,74,this::bind);
        overview.addView(rows.list,new LinearLayout.LayoutParams(-1,0,1));
        ui.watch(search,this::filter);
        filter();
    }

    private void filter() {
        List<JSONObject> visible=new ArrayList<>();
        String query=search.getText().toString();
        for(JSONObject valk:m.avatars) {
            String family=valk.optString("group");
            if((group.equals("全部")||group.equals(family)) && (matches(name(valk),query)||matches(family,query))) visible.add(valk);
        }
        rows.set(visible);
        rows.list.setSelection(0);
    }

    private void bind(ArtRows.Row row,JSONObject valk) {
        JSONObject value=m.avatar(id(valk));
        boolean unlocked=value.optBoolean("unlocked");
        String rank=value.optString("rank");
        row.labels(name(valk),unlocked?"Lv."+value.optInt("lv")+" · "+gearName(value.optInt("slot0"))+
                " · "+(obj(m.data,"skills").optJSONArray(key(id(valk)))==null?"技能资料暂未开放":skillsMax(id(valk))?"技能满级":"技能未满级"):"",unlocked?rank:"未解锁",rankColor(rank),!unlocked);
        int tint="B".equals(rank)?0xff194069:"A".equals(rank)?0xff49345d:0xff55452b;
        row.badge.setBackground(ui.shape(unlocked?tint:0xff303d4e,0,5));
        ui.padding(row.badge,5,3);
        e.art.bind(row.icon,m.avatarMeta(id(valk)).optString("icon"),!unlocked,ui.px(48));
        row.action("详情 ›",()->open(valk));
    }

    private int rankColor(String rank) {
        switch(rank) {
            case "B":return 0xff8fd5ff;
            case "A":return 0xffd2aaff;
            case "S":case "SS":case "SSS":return 0xffffd76b;
            default:return MUTED;
        }
    }

    boolean back() {
        if(detail==null) return false;
        root.removeView(detail);
        detail=null;selected=null;
        detailUpdates.clear();
        overview.setVisibility(View.VISIBLE);
        rows.refreshVisible();
        return true;
    }

    void refresh() {
        rows.refreshVisible();
        if(detail!=null) detailUpdates.forEach(Runnable::run);
    }

    private void open(JSONObject valk) {
        selected=valk;
        int id=id(valk);
        LinearLayout content=e.content();
        LinearLayout top=ui.row();
        top.addView(ui.button("‹ 返回列表",false,this::back));
        ui.weight(top,new View(e.activity));
        ImageView portrait=e.icon(50);
        top.addView(portrait);ui.space(top,6);
        TextView heading=ui.title(name(valk));
        heading.setTextColor(0xff80d9fa);
        top.addView(heading);
        content.addView(top);ui.space(content,10);
        LinearLayout availability=ui.card(content,"");
        LinearLayout affection=ui.row();
        ui.weight(affection,ui.text("好感",15,TEXT));
        TextView heartChoice=ui.choice("");
        affection.addView(heartChoice);ui.space(affection,8);
        affection.addView(ui.button("应用",false,()->{
            if(heart!=valk().optInt("heart")) change("调整好感至 "+heartLabel(heart),()->put(valk(),"heart",heart));
        }));
        availability.addView(affection);ui.space(availability,8);
        TextView unlock=ui.button("",false,()->toggleUnlocked(id));
        availability.addView(unlock);
        error=ui.text("",12,ERROR);
        availability.addView(error);
        detailUpdates.add(()->{
            boolean on=valk().optBoolean("unlocked");
            e.art.bind(portrait,m.avatarMeta(id).optString("icon"),!on,ui.px(50));
            affection.setVisibility(on?View.VISIBLE:View.GONE);
            showText(unlock,on?"设为未解锁":"解锁");
            String reason=unlockError(id);
            showText(error,reason);
            error.setVisibility(reason.isEmpty()?View.GONE:View.VISIBLE);
            ui.enabled(unlock,reason.isEmpty());
            heart=valk().optInt("heart");
            showText(heartChoice,heartLabel(heart)+"  ⌄");
            if(unlockedPanels!=null) unlockedPanels.setVisibility(on?View.VISIBLE:View.GONE);
        });
        List<String> hearts=new ArrayList<>();
        JSONArray heartValues=m.data.optJSONArray("heartAffection");
        for(int i=0;i<heartValues.length();i++) hearts.add(i+"心");
        heartChoice.setOnClickListener(v->ui.choose(heartChoice,hearts,i->{
            heart=heartValues.optInt(i);showText(heartChoice,hearts.get(i)+"  ⌄");
        }));
        unlockedPanels=ui.column();
        content.addView(unlockedPanels);
        statusPanel(id);
        loadout(id);
        skills(id);
        recommended();
        detail=ui.scroll(content);
        overview.setVisibility(View.GONE);
        root.addView(detail,new FrameLayout.LayoutParams(-1,-1));
        refresh();
    }

    private JSONObject valk() { return m.avatar(id(selected)); }

    private String unlockError(int id) {
        boolean on=valk().optBoolean("unlocked");
        if(on) {
            int count=0;
            for(JSONObject db:m.avatars) if(m.avatar(id(db)).optBoolean("unlocked")) count++;
            if(count==1) return "至少保留一名已解锁女武神";
        } else if(m.bag().length()>=m.captain().optLong("capacity")) return "装备仓库没有空位";
        JSONArray pairs=m.data.optJSONArray("awakeningPairs");
        for(int i=0;i<pairs.length();i++) {
            JSONArray pair=pairs.optJSONArray(i);
            int related=on?pair.optInt(1):pair.optInt(0);
            if(id==(on?pair.optInt(0):pair.optInt(1)) && m.avatar(related).optBoolean("unlocked")==on) {
                for(JSONObject db:m.avatars) if(id(db)==related)
                    return on?"请先将 "+name(db)+" 设为未解锁":"请先解锁 "+name(db);
            }
        }
        if(!on && m.starterWeapon(id)==null) return "没有可用的初始武器";
        return "";
    }

    private void toggleUnlocked(int id) {
        if(!unlockError(id).isEmpty()) return;
        if(valk().optBoolean("unlocked")) {
            e.confirm("将 "+name(selected)+" 设为未解锁？","设为未解锁",()->change("设为未解锁",()->{
                put(valk(),"unlocked",false);
                for(int slot=0;slot<SLOTS.length;slot++) put(valk(),"slot"+slot,0);
                put(valk(),"costume",0);
            }));
        } else change("解锁",()->m.unlock(m.current,selected,false));
    }

    private void change(String label,Runnable operation) {
        e.edit(name(selected)+" · "+label,operation);
    }

    private void statusPanel(int id) {
        LinearLayout card=ui.card(unlockedPanels,"角色状态与技能");
        LinearLayout row=ui.row();
        TextView rank=ui.text("",12,MUTED);
        ui.weight(row,rank);
        TextView max=ui.button("满星满级",false,()->change("设为 SSS Lv.80",()->{
            put(valk(),"rank","SSS");put(valk(),"lv",80);
        }));
        row.addView(max);ui.space(row,5);
        TextView skill=ui.button("技能一键满级",false,()->change("技能一键满级",()->{
            put(valk(),"skillsMax",true);valk().remove("skills");
        }));
        row.addView(skill);card.addView(row);
        detailUpdates.add(()->{
            showText(rank,valk().optString("rank")+" · Lv."+valk().optInt("lv"));
            rank.setTextColor(rankColor(valk().optString("rank")));
            ui.enabled(max,m.valkCap()>=80 && (!"SSS".equals(valk().optString("rank"))||valk().optInt("lv")<80));
            boolean hasSkills=obj(m.data,"skills").optJSONArray(key(id))!=null;
            showText(skill,hasSkills?"技能一键满级":"技能资料暂未开放");
            ui.enabled(skill,hasSkills&&!skillsMax(id));
        });
        ui.space(card,8);
        LinearLayout clothing=ui.row();
        ui.weight(clothing,ui.text("服装",14,MUTED));
        TextView costume=ui.choice("默认装甲");
        clothing.addView(costume);card.addView(clothing);
        List<JSONObject> dresses=new ArrayList<>();
        for(JSONObject item:m.catalog) if("服装".equals(item.optString("cat"))&&contains(item.optJSONArray("avatarIDs"),id)) dresses.add(item);
        detailUpdates.add(()->{
            JSONObject item=m.item(valk().optInt("costume"));
            showText(costume,(item==null?"默认装甲":item.optString("costumeName"))+"  ⌄");
        });
        costume.setOnClickListener(v->{
            List<Integer> ids=new ArrayList<>();ids.add(0);
            List<String> options=new ArrayList<>();options.add("默认装甲");
            for(JSONObject dress:dresses) if(owns(id(dress))) {
                ids.add(id(dress));options.add(dress.optString("costumeName"));
            }
            ui.choose(costume,options,i->{
                if(valk().optInt("costume")!=ids.get(i)) change("换上 "+options.get(i),()->put(valk(),"costume",ids.get(i)));
            });
        });
        if(!dresses.isEmpty()) {
            LinearLayout ownership=fold(card,"已拥有服装");
            for(JSONObject dress:dresses) {
                int costumeId=id(dress);
                LinearLayout line=ui.row();
                ImageView icon=e.icon(35);
                e.art.bind(icon,e.itemPath(dress),false,ui.px(35));
                line.addView(icon);ui.space(line,6);
                ui.weight(line,ui.text(dress.optString("costumeName"),13,TEXT));
                TextView toggle=ui.button("",false,()->change((owns(costumeId)?"取消拥有 ":"设为拥有 ")+dress.optString("costumeName"),()->{
                    if(owns(costumeId)) {
                        obj(m.current,"dresses").remove(key(costumeId));
                        for(JSONObject db:m.avatars) {
                            JSONObject valk=m.avatar(id(db));
                            if(valk.optInt("costume")==costumeId) put(valk,"costume",0);
                        }
                    } else put(obj(m.current,"dresses"),key(costumeId),true);
                }));
                detailUpdates.add(()->showText(toggle,owns(costumeId)?"取消拥有":"设为拥有"));
                line.addView(toggle);ownership.addView(line);
            }
        }
    }

    private String heartLabel(int value) {
        JSONArray thresholds=m.data.optJSONArray("heartAffection");
        int hearts=0;
        for(int i=1;i<thresholds.length();i++) if(value>=thresholds.optInt(i)) hearts=i;
        return hearts+"心";
    }

    private boolean owns(int costume) { return obj(m.current,"dresses").optBoolean(key(costume)); }

    private LinearLayout fold(LinearLayout parent,String label) {
        LinearLayout inner=ui.column();
        inner.setVisibility(View.GONE);
        LinearLayout header=ui.row();
        ui.weight(header,ui.text(label,15,TEXT));
        TextView trigger=ui.button("展开",false,()->{});
        trigger.setOnClickListener(v->{
            boolean opening=inner.getVisibility()!=View.VISIBLE;
            inner.setVisibility(opening?View.VISIBLE:View.GONE);
            showText(trigger,opening?"收起":"展开");
        });
        header.addView(trigger);
        parent.addView(header);
        parent.addView(inner);
        return inner;
    }

    private String gearName(int instance) {
        JSONObject gear=m.gear(instance);
        if(gear==null) return "未装备";
        JSONObject item=m.gearMeta(gear);
        return name(item)+" ("+item.optInt(gear.optBoolean("max")?"maxStars":"stars")+"★ Lv."+gear.optInt("lv")+")";
    }

    private void loadout(int id) {
        LinearLayout card=ui.card(unlockedPanels,"当前配装");
        for(int i=0;i<2;i++) {
            LinearLayout row=ui.row();
            for(int j=0;j<2;j++) {
                int slot=i*2+j;
                LinearLayout tile=ui.column();
                tile.setGravity(Gravity.CENTER);
                ui.padding(tile,8,10);
                tile.setBackground(ui.shape(INPUT,LINE,8));
                TextView name=ui.text(SLOTS[slot],14,TEXT);
                tile.addView(name);
                ImageView icon=e.icon(43);
                tile.addView(icon);
                TextView value=ui.text("",13,TEXT);
                value.setGravity(Gravity.CENTER);
                tile.addView(value);
                tile.setOnClickListener(v->chooseGear(id,slot));
                detailUpdates.add(()->{
                    int instance=valk().optInt("slot"+slot);
                    JSONObject gear=m.gear(instance);
                    icon.setVisibility(gear==null?View.GONE:View.VISIBLE);
                    e.art.bind(icon,gear==null?"":e.itemPath(m.gearMeta(gear)),false,ui.px(43));
                    showText(value,gearName(instance));
                });
                if(j>0) ui.space(row,6);
                ui.weight(row,tile);
            }
            LinearLayout.LayoutParams p=ui.size(-1,-2);
            p.bottomMargin=ui.px(6);
            card.addView(row,p);
        }
    }

    private boolean eligible(JSONObject item,int avatar,int slot) {
        if(slot==0) return "武器".equals(item.optString("cat")) &&
                contains(m.avatarMeta(avatar).optJSONArray("weaponBaseTypes"),item.optInt("baseType"));
        return "圣痕".equals(item.optString("cat"))&&item.optInt("baseType")==slot;
    }

    private void chooseGear(int avatar,int slot) {
        Ui.Sheet sheet=ui.sheet("更换"+SLOTS[slot]);
        if(slot>0 && valk().optInt("slot"+slot)>0) sheet.content.addView(ui.button("卸下圣痕",false,()->{
            change("卸下 "+SLOTS[slot],()->put(valk(),"slot"+slot,0));sheet.close();
        }));
        List<String> options=Arrays.asList("全部","未装备","已装备","新增装备");
        ArtRows.Picker<Integer> picker=new ArtRows.Picker<>(e,"搜索"+SLOTS[slot],options,(query,filter)->{
            List<Integer> candidates=new ArrayList<>();
            if(filter==3) {
                for(JSONObject item:m.catalog)
                    if(item.optBoolean("gear") && eligible(item,avatar,slot) && matches(name(item),query)) candidates.add(-id(item));
                return candidates;
            }
            m.bag().keys().forEachRemaining(key->{
                int instance=Integer.parseInt(key);
                JSONObject item=m.gearMeta(m.gear(instance));
                JSONObject owner=m.owner(instance);
                if(eligible(item,avatar,slot) && matches(name(item),query) &&
                    (filter==0||(filter==1)==(owner==null))) candidates.add(instance);
            });
            Collections.sort(candidates);
            return candidates;
        },(row,instance)->{
            if(instance<0) {
                JSONObject item=m.item(-instance);
                row.labels(name(item),item.optInt("stars")+"★ · Lv.1","",TEXT,false);
                e.art.bind(row.icon,e.itemPath(item),false,ui.px(48));
                row.action("添加并装备",()->{
                    if(m.bag().length()>=m.captain().optLong("capacity")) {
                        Toast.makeText(e.activity,"装备仓库已满",Toast.LENGTH_SHORT).show();
                        return;
                    }
                    change("添加并装备 "+name(item),()->put(valk(),"slot"+slot,m.addGear(m.current,item,false)));
                    sheet.close();
                });
                ui.enabled(row.action,m.bag().length()<m.captain().optLong("capacity"));
                row.card.setClickable(row.action.isEnabled());
                return;
            }
            JSONObject item=m.gearMeta(m.gear(instance));
            JSONObject owner=m.owner(instance);
            int current=valk().optInt("slot"+slot);
            row.labels(gearName(instance),owner==null?"未装备":"持有："+name(owner),"",TEXT,false);
            e.art.bind(row.icon,e.itemPath(item),false,ui.px(48));
            row.action(current==instance?"已装备":"装备",()->{
                if(instance==current) return;
                int previousSlot=m.ownerSlot(instance);
                if(slot==0 && owner!=null && (current==0 || !eligible(m.gearMeta(m.gear(current)),id(owner),0))) {
                    Toast.makeText(e.activity,"原持有者无法使用交换的武器",Toast.LENGTH_SHORT).show();
                    return;
                }
                change("装备 "+name(item),()->{
                    if(owner!=null) put(m.avatar(id(owner)),"slot"+previousSlot,slot==0?current:0);
                    put(valk(),"slot"+slot,instance);
                });
                sheet.close();
            });
            boolean canSwap=slot!=0 || owner==null || current==instance ||
                    (current!=0 && eligible(m.gearMeta(m.gear(current)),id(owner),0));
            ui.enabled(row.action,current!=instance&&canSwap);
            row.card.setClickable(row.action.isEnabled());
        });
        sheet.content.addView(picker.root);
        sheet.show();
    }

    private void recommended() {
        LinearLayout card=ui.card(unlockedPanels,"一键装备推荐装");
        LinearLayout toolbar=ui.row();
        String[] tiers={"superior","newbie"};
        String[] labels={"毕业装","新手装"};
        int[] tier={0};
        JSONObject[] pieces=new JSONObject[4];
        TextView[] names=new TextView[4];
        ImageView[] images=new ImageView[4];
        TextView[] buttons=new TextView[2];
        card.addView(toolbar);
        for(int slot=0;slot<4;slot++) {
            LinearLayout line=ui.row();
            images[slot]=e.icon(36);
            line.addView(images[slot]);ui.space(line,9);
            names[slot]=ui.text("",13,TEXT);
            ui.weight(line,names[slot]);
            card.addView(line);
        }
        CheckBox max=new CheckBox(e.activity);
        max.setText("补发装备满星满级");
        max.setChecked(true);
        card.addView(max);
        TextView error=ui.text("",12,ERROR);
        card.addView(error);
        TextView equip=ui.button("一键装备毕业装",true,()->change("一键装备"+labels[tier[0]],()->{
            for(int slot=0;slot<4;slot++) put(valk(),"slot"+slot,m.addGear(m.current,pieces[slot],max.isChecked()));
        }));
        card.addView(equip);
        Runnable bind=()->{
            boolean valid=true;
            for(int slot=0;slot<4;slot++) {
                JSONObject item=m.recommendedPiece(selected,tiers[tier[0]],slot,max.isChecked());
                pieces[slot]=item;
                valid &= item!=null && eligible(item,id(selected),slot);
                showText(names[slot],SLOTS[slot]+" · "+(item==null?"":name(item)));
                e.art.bind(images[slot],item==null?"":e.itemPath(item),false,ui.px(36));
            }
            boolean room=m.bag().length()+4<=m.captain().optLong("capacity");
            String message=!valid?"推荐装缺少装备":room?"":"装备仓库需要 4 个空位";
            showText(error,message);
            error.setVisibility(message.isEmpty()?View.GONE:View.VISIBLE);
            showText(equip,"一键装备"+labels[tier[0]]);
            ui.enabled(equip,valid&&room);
        };
        max.setOnCheckedChangeListener((button,checked)->bind.run());
        for(int i=0;i<2;i++) {
            final int choice=i;
            buttons[i]=ui.button(labels[i],i==0,()->{
                tier[0]=choice;
                for(int j=0;j<2;j++) ui.style(buttons[j],j==choice);
                bind.run();
            });
            toolbar.addView(buttons[i]);ui.space(toolbar,6);
        }
        detailUpdates.add(bind);
    }

    private boolean skillsMax(int id) {
        JSONObject state=m.avatar(id);
        if(state.optBoolean("skillsMax")) return true;
        for(JSONObject skill:list(obj(m.data,"skills").optJSONArray(key(id)))) {
            for(JSONObject sub:list(skill.optJSONArray("subs")))
                if(obj(state,"skills").optInt(key(id(sub)),1)<sub.optInt("max")) return false;
        }
        return true;
    }

    private void skills(int id) {
        LinearLayout card=ui.card(unlockedPanels,"");
        LinearLayout fold=fold(card,"技能");
        if(obj(m.data,"skills").optJSONArray(key(id))==null) fold.addView(ui.text("技能资料暂未开放",13,MUTED));
        for(JSONObject skill:list(obj(m.data,"skills").optJSONArray(key(id)))) {
            fold.addView(ui.title(name(skill)));
            ui.space(fold,5);
            for(JSONObject sub:list(skill.optJSONArray("subs"))) {
                int max=sub.optInt("max");
                String key=key(id(sub));
                Ui.Numeric level=ui.new Numeric(1,()->1,()->max);
                LinearLayout row=ui.row();
                ui.weight(row,ui.text(name(sub),13,TEXT));
                row.addView(level.box,ui.size(78,-2));ui.space(row,5);
                TextView apply=level.apply("应用",false,n->change(name(sub)+" 升至 Lv."+n,()->{
                    if(valk().optBoolean("skillsMax")) {
                        for(JSONObject group:list(obj(m.data,"skills").optJSONArray(key(id))))
                            for(JSONObject entry:list(group.optJSONArray("subs")))
                                put(obj(valk(),"skills"),key(id(entry)),entry.optInt("max"));
                    }
                    put(valk(),"skillsMax",false);
                    put(obj(valk(),"skills"),key,n);
                }));
                row.addView(apply);fold.addView(row);ui.space(fold,5);
                detailUpdates.add(()->{
                    level.set(valk().optBoolean("skillsMax")?max:obj(valk(),"skills").optInt(key,1));
                    ui.enabled(apply,level.valid());
                });
            }
        }
    }
}

