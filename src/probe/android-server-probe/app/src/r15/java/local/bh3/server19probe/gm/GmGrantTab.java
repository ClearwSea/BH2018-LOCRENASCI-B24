package local.bh3.server19probe.gm;

import android.view.*;
import android.widget.*;
import org.json.*;
import java.util.*;

final class GmGrantTab {
    final LinearLayout view;
    private final GmUi ui;
    private final GmData data;
    private final GmArtwork art;
    private final List<JSONObject> filtered=new ArrayList<>();
    private final String[] categories={"全部","武器","圣痕","材料","碎片","服装","模板"};
    private final TextView[] chips=new TextView[7];
    private final TextView[] groups=new TextView[6];
    private final String[] roles={"琪亚娜","芽衣","布洛妮娅","姬子","德丽莎","符华"};
    private final ListView list;
    private final BaseAdapter adapter;
    private final LinearLayout details, gearControls, quantity, template, item;
    private final FrameLayout middle;
    private final TextView empty, name, badge, templateName, error, grant, counter, prev, next, initial, full, newbie, advanced;
    private final ImageView large;
    private final ImageView[] pieceArt=new ImageView[4];
    private final TextView[] pieceName=new TextView[4];
    private final EditText search, amount;
    private final JSONObject[] pieces=new JSONObject[4];
    private JSONObject selected;
    private int category, page, group=-1;
    private boolean maxed, superior, changingCategory;

    GmGrantTab(GmUi ui,GmData data,GmArtwork art) {
        this.ui=ui; this.data=data; this.art=art;
        view=ui.row(); ui.pad(view,10);
        LinearLayout left=ui.col(); details=ui.col();
        ui.weight(view,left,58); ui.gap(view,10); ui.weight(view,details,42);
        for(int offset=0;offset<7;offset+=6) {
            LinearLayout bar=ui.row(); ui.add(left,bar,-1,30);
            for(int i=offset;i<Math.min(7,offset+6);i++) {
                final int cat=i;
                chips[i]=ui.button(categories[i],()->switchCategory(cat));
                ui.add(bar,chips[i],-2,26); ui.gap(bar,4);
            }
            if(offset==6) for(int i=0;i<groups.length;i++) {
                final int role=i;
                groups[i]=ui.button(roles[i],()->{group=group==role?-1:role; refilter();});
                groups[i].setPadding(ui.px(5),0,ui.px(5),0);
                ui.add(bar,groups[i],-2,24); ui.gap(bar,3);
            }
        }
        ui.gap(left,3);
        list=new ListView(ui.activity); list.setDivider(null);
        list.setSelector(android.R.color.transparent); ui.weight(left,list,1);
        adapter=new BaseAdapter() {
            @Override public int getCount() { return Math.max(0,Math.min(10,filtered.size()-page*10)); }
            @Override public JSONObject getItem(int p) { return filtered.get(page*10+p); }
            @Override public long getItemId(int p) { return getItem(p).optInt("id"); }
            @Override public View getView(int p,View recycled,ViewGroup parent) {
                GrantRow row=recycled==null?new GrantRow():(GrantRow)recycled;
                row.bind(getItem(p)); return row;
            }
        };
        list.setAdapter(adapter);
        ui.gap(left,5); ui.line(left); ui.gap(left,4);
        LinearLayout nav=ui.row(); nav.setGravity(Gravity.CENTER);
        prev=ui.button("‹ 上一页",()->go(page-1)); next=ui.button("下一页 ›",()->go(page+1));
        counter=ui.label("",13,GmUi.TEXT); counter.setGravity(Gravity.CENTER);
        ui.add(nav,prev,67,31); ui.add(nav,counter,97,31); ui.add(nav,next,67,31); ui.add(left,nav,-1,31);

        search=ui.input("","搜索物品",false); search.setContentDescription("搜索物品"); ui.add(details,search,-1,28);
        ui.gap(details,5); middle=new FrameLayout(ui.activity); ui.weight(details,middle,1);
        empty=ui.label("",12,GmUi.DIM); empty.setGravity(Gravity.CENTER);
        middle.addView(empty,new FrameLayout.LayoutParams(-1,-1));
        item=ui.col(); item.setGravity(Gravity.CENTER);
        middle.addView(item,new FrameLayout.LayoutParams(-1,-1));
        large=new ImageView(ui.activity); large.setBackground(ui.shape(GmUi.FIELD,GmUi.EDGE,10)); ui.pad(large,5);
        ui.add(item,large,80,80); ui.gap(item,4);
        name=ui.title(""); badge=ui.label("",11,GmUi.DIM);
        ui.add(item,name,-2,19); ui.add(item,badge,-2,19);
        template=ui.card(7); middle.addView(template,new FrameLayout.LayoutParams(-1,-2));
        LinearLayout top=ui.row(); ui.add(template,top,-1,27);
        templateName=ui.label("",11,GmUi.TEXT); ui.single(templateName);
        top.addView(templateName,new LinearLayout.LayoutParams(0,-1,1));
        newbie=ui.button("新手推荐",()->{superior=false; renderSelection();});
        advanced=ui.button("毕业装",()->{superior=true; renderSelection();});
        ui.add(top,newbie,-2,23); ui.add(top,advanced,-2,23);
        for(int r=0;r<2;r++) {
            LinearLayout bar=ui.row(); ui.add(template,bar,-1,32);
            for(int c=0;c<2;c++) {
                int i=r*2+c; LinearLayout cell=ui.row(); ui.weight(bar,cell,1);
                pieceArt[i]=new ImageView(ui.activity); ui.add(cell,pieceArt[i],28,26); ui.gap(cell,3);
                pieceName[i]=ui.label("",10,GmUi.TEXT); ui.single(pieceName[i]); ui.weight(cell,pieceName[i],1);
            }
        }
        error=ui.label("",11,GmUi.RED); ui.add(details,error,-1,20);
        gearControls=ui.row(); gearControls.setGravity(Gravity.CENTER);
        initial=ui.button("初始状态",()->{maxed=false; updateControls();});
        full=ui.button("满星满级",()->{maxed=true; updateControls();});
        ui.add(gearControls,initial,-2,25); ui.add(gearControls,full,-2,25);
        ui.add(details,gearControls,-1,26);
        quantity=ui.row(); quantity.setGravity(Gravity.CENTER);
        ui.add(quantity,ui.label("数量",12,GmUi.DIM),-2,-1); ui.gap(quantity,6);
        amount=ui.input("1","",true); amount.setContentDescription("数量"); ui.add(quantity,amount,78,28);
        ui.add(details,quantity,-1,28); ui.gap(details,8);
        grant=ui.button("立即发放",this::grant); ui.style(grant,true); ui.add(details,grant,-1,28);
        list.setOnItemClickListener((parent,v,p,id)->{
            selected=(JSONObject)adapter.getItem(p); maxed=false; amount.setText("1");
            for(int i=0;i<list.getChildCount();i++) ((GrantRow)list.getChildAt(i)).highlight();
            renderSelection();
        });
        data.observers.add(this::updateControls);
        ui.watch(amount,this::updateControls);
        ui.watch(search,()->{if(!changingCategory) refilter();});
        refilter();
    }

    private boolean templates() { return category==6; }

    private void switchCategory(int cat) {
        if(cat==category) { if(templates()&&group!=-1) {group=-1; refilter();} return; }
        category=cat; group=-1; superior=false;
        changingCategory=true;
        search.setText(""); search.setHint(templates()?"搜索女武神":"搜索物品");
        search.setContentDescription(search.getHint()); changingCategory=false;
        refilter();
    }

    private void refilter() {
        for(int i=0;i<chips.length;i++) ui.chip(chips[i],category==i);
        for(int i=0;i<groups.length;i++) {
            groups[i].setVisibility(templates()?View.VISIBLE:View.GONE); ui.chip(groups[i],group==i);
        }
        String query=search.getText().toString().trim().toLowerCase(Locale.ROOT);
        filtered.clear();
        List<JSONObject> source=templates()?data.valkyries:category==0?data.items:
                data.byCategory.getOrDefault(categories[category],Collections.emptyList());
        for(JSONObject row:source) {
            if(!templates()&&(row.optBoolean("saveOnly")||category>0&&!categories[category].equals(row.optString("cat")))) continue;
            if(templates()&&group>=0&&!roles[group].equals(row.optString("group"))) continue;
            if(row.optString("name").toLowerCase(Locale.ROOT).contains(query)
                ||!templates()&&(row.optString("id").equals(query)
                    ||row.optString("searchAliases").toLowerCase(Locale.ROOT).contains(query))
                ||templates()&&row.optString("group").contains(query)) filtered.add(row);
        }
        go(0);
        empty.setText(filtered.isEmpty()?"没有匹配结果":templates()?"选择女武神":"选择要发放的物品");
    }

    private void go(int nextPage) {
        int pages=Math.max(1,(filtered.size()+9)/10);
        page=Math.max(0,Math.min(nextPage,pages-1)); selected=null;
        adapter.notifyDataSetChanged();
        if(adapter.getCount()>0) list.setSelection(0);
        counter.setText("第 "+(page+1)+" / "+pages+" 页");
        ui.enabled(prev,page>0); ui.enabled(next,page+1<pages); renderSelection();
    }

    private void renderSelection() {
        empty.setVisibility(selected==null?View.VISIBLE:View.GONE);
        item.setVisibility(selected!=null&&!templates()?View.VISIBLE:View.GONE);
        template.setVisibility(selected!=null&&templates()?View.VISIBLE:View.GONE);
        if(selected!=null) {
            if(templates()) {
                templateName.setText(selected.optString("name")); ui.style(newbie,!superior); ui.style(advanced,superior);
                String[] keys={"weapon","st1","st2","st3"};
                JSONObject adv=selected.optJSONObject("adv");
                JSONObject set=adv==null?null:adv.optJSONObject(superior?"superior":"newbie");
                String[] fuka=superior?new String[]{"防护腕甲","绯玉丸(上)","绯玉丸(中)","绯玉丸(下)"}
                    :new String[]{"防护腕甲","呼邪(上)","呼邪(中)","呼邪(下)"};
                JSONObject avatar=data.avatars.optJSONObject(selected.optString("id"));
                JSONArray weaponTypes=avatar==null?null:avatar.optJSONArray("weaponBaseTypes");
                for(int i=0;i<4;i++) {
                    String title=selected.optInt("id")==601?fuka[i]:set==null?"":set.optString(keys[i]);
                    JSONArray nativeIds=selected.optJSONArray(superior?"superior_ids":"newbie_ids");
                    pieces[i]=nativeIds==null?null:data.byId.get(nativeIds.optInt(i));
                    if(pieces[i]!=null) title=pieces[i].optString("name");
                    if(nativeIds==null) for(JSONObject candidate:data.items) {
                        if(!candidate.optBoolean("gear")||!title.equals(candidate.optString("name"))) continue;
                        int type=candidate.optInt("baseType");
                        if(i==0 ? "武器".equals(candidate.optString("cat"))&&allows(weaponTypes,type)
                            : "圣痕".equals(candidate.optString("cat"))&&type==i) { pieces[i]=candidate; break; }
                    }
                    pieceName[i].setText(title.isEmpty()?"未装备":title);
                    art.bind(pieceArt[i],data.icon(pieces[i],false),ui.px(30));
                }
            } else {
                art.bind(large,data.icon(selected,false),ui.px(80));
                name.setText(selected.optString("name")); badge.setText(selected.optString("cat"));
            }
        }
        updateControls();
    }

    private static boolean allows(JSONArray types,int value) {
        if(types==null) return false;
        for(int i=0;i<types.length();i++) if(types.optInt(i)==value) return true;
        return false;
    }

    private void updateControls() {
        boolean gear=selected!=null&&(templates()||selected.optBoolean("gear"));
        boolean count=selected!=null&&!gear&&!"服装".equals(selected.optString("cat"));
        gearControls.setVisibility(gear?View.VISIBLE:View.GONE);
        quantity.setVisibility(count?View.VISIBLE:View.GONE);
        ui.style(initial,!maxed); ui.style(full,maxed);
        String problem="";
        if(selected!=null) {
            if(templates()&&Arrays.stream(pieces).anyMatch(piece->piece==null||piece.optBoolean("saveOnly")))
                problem="有装备暂不可发放";
            else if(count&&grantLimit()==0) problem="已达到持有上限";
            else if(count&&GmUi.integer(amount,grantLimit())<1)
                problem="输入 1–"+grantLimit()+" 的整数";
            else if(!templates() && selected.optBoolean("saveOnly")) problem="暂不可发放";
        }
        error.setText(problem); error.setVisibility(problem.isEmpty()?View.GONE:View.VISIBLE);
        grant.setText(templates()?"一键发放整套":"立即发放"); ui.enabled(grant,selected!=null&&problem.isEmpty());
    }

    private void grant() {
        if (templates()) {
            JSONArray items = new JSONArray();
            for (JSONObject piece : pieces) items.put(piece.optInt("id"));
            data.commands.send(GmCommands.command("grant_template","items",items,"maxed",maxed),
                    reply -> { ui.toast("已发放整套装备"); data.refresh(); });
        } else {
            boolean gear = selected.optBoolean("gear");
            long count = gear || "服装".equals(selected.optString("cat")) ? 1 : GmUi.integer(amount,grantLimit());
            if (count < 1) return;
            String name = selected.optString("name");
            data.commands.send(GmCommands.command("grant","item",selected.optInt("id"),"quantity",count,"maxed",gear && maxed),
                    reply -> { ui.toast("已发放 " + name); data.refresh(); });
        }
    }

    private long grantLimit() {
        return data.grantLimit(selected,data.section("owned").optLong(selected.optString("id"),0));
    }

    private final class GrantRow extends LinearLayout {
        final LinearLayout card;
        final ImageView icon;
        final TextView title, type;
        JSONObject row;
        GrantRow() {
            super(ui.activity); setOrientation(VERTICAL);
            setPadding(0,0,ui.px(8),ui.px(4));
            card=ui.row(); ui.pad(card,8); ui.add(this,card,-1,54);
            icon=new ImageView(ui.activity); ui.add(card,icon,40,40); ui.gap(card,6);
            title=ui.label("",12,GmUi.TEXT); ui.single(title); ui.weight(card,title,1);
            type=ui.label("",11,GmUi.DIM); ui.pad(type,4); type.setBackground(ui.shape(0xff222d3c,0,4));
            ui.add(card,type,-2,-2);
        }
        void bind(JSONObject value) {
            row=value; card.getLayoutParams().height=ui.px(templates()?62:54);
            icon.getLayoutParams().width=ui.px(templates()?47:40);
            icon.getLayoutParams().height=ui.px(templates()?47:40);
            art.bind(icon,data.icon(row,templates()),ui.px(48));
            title.setText(row.optString("name")); type.setText(row.optString(templates()?"group":"cat"));
            highlight();
        }
        void highlight() {
            boolean active=row==selected;
            card.setBackground(ui.shape(active?0xff152f41:GmUi.FIELD,active?GmUi.BLUE:GmUi.EDGE,6));
        }
    }
}

