package local.bh3.server19probe.gm;

import android.content.Context;

import org.json.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

final class GmData {
    final JSONObject data;
    final GmCommands commands;
    JSONObject state = new JSONObject();
    final List<Runnable> observers = new ArrayList<>();
    final List<JSONObject> items, valkyries, slots, packs;
    final Map<Integer,JSONObject> byId=new HashMap<>();
    final Map<String,List<JSONObject>> byCategory=new HashMap<>();
    final JSONObject images, avatars, choices, roots;
    static JSONObject read(InputStream stream) throws IOException, JSONException {
        try (InputStream in=stream; ByteArrayOutputStream bytes=new ByteArrayOutputStream()) {
            byte[] buffer=new byte[8192];
            for(int n;(n=in.read(buffer))!=-1;) bytes.write(buffer,0,n);
            return new JSONObject(new String(bytes.toByteArray(),StandardCharsets.UTF_8).replaceFirst("^\uFEFF",""));
        }
    }

    GmData(Context context, GmCommands commands) throws IOException,JSONException {
        this.commands=commands;
        data=read(context.getAssets().open("prototype-data.json"));
        images=data.getJSONObject("images"); avatars=data.getJSONObject("avatars"); roots=data.getJSONObject("gearRoots");
        File runtime=new File(context.getFilesDir(),"runtime/gm-catalog.json");
        JSONObject live=runtime.isFile()?read(new FileInputStream(runtime)):null;
        items=objects(data.getJSONArray("catalog"));
        if(live!=null) {
            JSONObject liveItems=live.getJSONObject("items");
            Set<String> known=new HashSet<>();
            for(JSONObject item:items) {
                String id=item.optString("id");
                known.add(id);
                JSONObject row=liveItems.optJSONObject(id);
                item.put("saveOnly",row==null||!row.optBoolean("available"));
                if(row!=null) {
                    String prevIcon=item.optString("icon",images.optString(item.optString("name")));
                    if(!prevIcon.isEmpty()) item.put("icon",prevIcon);
                    // Live titles are for display. Keep the packaged material aliases searchable.
                    item.put("searchAliases",item.optString("name"));
                    item.put("name",row.optString("name",item.optString("name")));
                    item.put("cat",row.optString("kind",item.optString("cat")));
                    item.put("limit",row.optInt("limit",item.optInt("limit")));
                    item.put("baseType",row.optInt("baseType",item.optInt("baseType")));
                }
            }
            for(Iterator<String> ids=liveItems.keys();ids.hasNext();) {
                String id=ids.next();
                JSONObject row=liveItems.getJSONObject(id);
                if(known.contains(id)) continue;
                String kind=row.optString("kind");
                boolean gear="武器".equals(kind)||"圣痕".equals(kind);
                items.add(new JSONObject(row.toString()).put("id",Integer.parseInt(id)).put("gear",gear)
                        .put("cat","服饰".equals(kind)?"服装":kind).put("saveOnly",!row.optBoolean("available")));
            }
        }
        valkyries=objects(live!=null && live.has("valkyries") ? live.getJSONArray("valkyries") : data.getJSONArray("valkyries"));
        if(valkyries.stream().noneMatch(v->v.optInt("id")==601)) {
            valkyries.add(0,new JSONObject("{\"id\":601,\"name\":\"女武神·迅羽\",\"group\":\"符华\"}"));
        }
        valkyries.sort(Comparator.comparingInt(v->v.optInt("id")==601?0:1));
        JSONObject shop=live==null?data.getJSONObject("shop"):live;
        slots=objects(shop.getJSONArray("slots")); choices=shop.getJSONObject("choices");
        packs=objects(data.getJSONArray("gmMaterialPacks"));
        for(JSONObject item:items) {
            byId.put(item.getInt("id"),item);
            if(!item.optBoolean("saveOnly"))
                byCategory.computeIfAbsent(item.optString("cat"), key->new ArrayList<>()).add(item);
        }
    }
    static List<JSONObject> objects(JSONArray a) {
        List<JSONObject> rows=new ArrayList<>();
        if(a!=null) for(int i=0;i<a.length();i++) {
            JSONObject row=a.optJSONObject(i);
            if(row!=null) rows.add(row);
        }
        return rows;
    }
    String icon(JSONObject row,boolean avatar) {
        if(row==null) return "";
        if(avatar) {
            JSONObject info=avatars.optJSONObject(row.optString("id"));
            return info==null?"":info.optString("icon");
        }
        String resolved=row.optString("icon",images.optString(row.optString("name")));
        if(resolved.isEmpty() && "碎片".equals(row.optString("cat"))) {
            int aid=row.optInt("id")-10000;
            JSONObject info=avatars.optJSONObject(String.valueOf(aid));
            if(info!=null) resolved=info.optString("icon");
        }
        return resolved;
    }
    JSONObject choice(JSONObject slot) { return choices.optJSONObject(slot.optString("group")); }
    String target(JSONObject slot) {
        String initial=slot.optString("default");
        if(initial.isEmpty()) {
            Iterator<String> keys=choice(slot).keys();
            for(int i=0;i<=slot.optInt("index")&&keys.hasNext();i++) initial=keys.next();
        }
        return section("slots").optString(slot.optString("key"),initial);
    }
    JSONObject section(String key) {
        JSONObject section=state.optJSONObject(key);
        return section==null?new JSONObject():section;
    }
    void accept(JSONObject reply) {
        state=reply;
        JSONObject choices24=reply.optJSONObject("choices24");
        if(choices24!=null) for(Iterator<String> keys=choices24.keys();keys.hasNext();) {
            String group=keys.next();
            try { choices.put(group,choices24.getJSONObject(group)); }
            catch(JSONException error) { throw new IllegalArgumentException(error); }
        }
        for(Runnable observer:observers) observer.run();
    }
    void refresh() { commands.send(GmCommands.command("state"),this::accept); }
    int unlock(String mode) { return data.optJSONObject("gmUnlockLevels").optInt(mode); }

    long grantLimit(JSONObject item,long owned) {
        int limit=item.optInt("limit");
        return limit<=0?9999:Math.max(0,Math.min(9999,limit-owned));
    }
}

