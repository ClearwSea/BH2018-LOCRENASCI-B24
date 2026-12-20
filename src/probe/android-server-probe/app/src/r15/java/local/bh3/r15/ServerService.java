package local.bh3.r15;

import android.app.*;
import android.content.Intent;
import android.os.*;
import android.util.Log;
import com.chaquo.python.Python;
import local.bh3.server19probe.PythonPlatform;
import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class ServerService extends Service {
    public void rewardNotice(String text) {
        new Handler(Looper.getMainLooper()).post(() ->
            android.widget.Toast.makeText(getApplicationContext(), text, android.widget.Toast.LENGTH_LONG).show());
    }

    public static final int STOP = 8;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayList<Messenger> stopReplies = new ArrayList<>();
    private volatile boolean running;
    private boolean stopping;
    private boolean stopped;
    private final Messenger endpoint = new Messenger(new Handler(Looper.getMainLooper(), m -> {
        if (m.replyTo == null || m.what < 1 || m.what > STOP) return true;
        if (m.what == STOP) { requestStop(m.replyTo); return true; }
        if (stopping || worker.isShutdown()) { respond(m.replyTo, 2, "游戏服务正在关闭"); return true; }
        final int op = m.what; final Messenger reply = m.replyTo;
        worker.execute(() -> {
            try {
                if (!Python.isStarted()) Python.start(PythonPlatform.create(this));
                if (!running && op == 1) {
                    Python.getInstance().getModule("process_guard").callAttr("acquire", this);
                    try { Python.getInstance().getModule("r15_entry").callAttr("start", this, op == 1); }
                    catch (Throwable error) { Python.getInstance().getModule("process_guard").callAttr("release"); throw error; }
                    running = true;
                }
                if (op != 1) {
                    if (!running) {
                        Python.getInstance().getModule("process_guard").callAttr("acquire", this);
                        try { Python.getInstance().getModule("r15_entry").callAttr("prepare", this); }
                        catch (Throwable error) { Python.getInstance().getModule("process_guard").callAttr("release"); throw error; }
                    }
                    Python.getInstance().getModule("r15_entry").callAttr("stop");
                    try {
                        com.chaquo.python.PyObject entry = Python.getInstance().getModule("r15_entry");
                        if (op <= 4) entry.callAttr("switch_save", op == 2 ? "full_level" : op == 3 ? "starter" : "starter_first_login");
                        else if (op == 5) entry.callAttr("import_save");
                        else if (op == 6) entry.callAttr("export_save");
                        else entry.callAttr("edit_save");
                        if (op <= 5) entry.callAttr("prepare_switched_save", this);
                    } finally { Python.getInstance().getModule("process_guard").callAttr("release"); running = false; }
                }
                respond(reply, op == 1 ? 1 : op == 6 ? 6 : 3, null);
            } catch (Throwable e) {
                Log.e("R15Server", "Operation failed", e);
                respond(reply, 2, e.toString());
            }
        });
        return true;
    }));

    private static void respond(Messenger client, int code, String error) {
        Message response = Message.obtain(null, code);
        if (error != null) {
            Bundle details = new Bundle(); details.putString("error", error); response.setData(details);
        }
        try { client.send(response); }
        catch (RemoteException e) { Log.d("R15Server", "Launcher disconnected", e); }
    }

    private void drainRuntime() {
        if (!running) return;
        Python.getInstance().getModule("r15_entry").callAttr("stop");
        Python.getInstance().getModule("process_guard").callAttr("release");
        running = false;
    }

    private void requestStop(Messenger client) {
        if (stopped) { if (client != null) respond(client, STOP, null); return; }
        if (client != null) stopReplies.add(client);
        if (stopping || worker.isShutdown()) return;
        stopping = true;
        worker.execute(() -> {
            String failure = null;
            try { drainRuntime(); }
            catch (Throwable e) {
                Log.e("R15Server", "Shutdown failed; retaining guard", e);
                failure = e.toString();
            }
            final String error = failure;
            main.post(() -> {
                if (error == null) {
                    stopped = true;
                    stopForeground(true);
                    stopSelf();
                }
                for (Messenger reply : stopReplies) respond(reply, error == null ? STOP : 2, error);
                stopReplies.clear();
                if (error != null) stopping = false;
            });
        });
    }
    @Override public void onCreate() {
        super.onCreate();
        if (Build.VERSION.SDK_INT >= 26) ((NotificationManager)getSystemService(NOTIFICATION_SERVICE))
            .createNotificationChannel(new NotificationChannel("r15", "游戏服务", NotificationManager.IMPORTANCE_LOW));
        Notification.Builder n = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, "r15") : new Notification.Builder(this);
        startForeground(15, n.setContentTitle("游戏服务").setContentText("离线单机模式").setSmallIcon(android.R.drawable.ic_dialog_info).build());
    }
    @Override public int onStartCommand(Intent i, int flags, int id) { return START_NOT_STICKY; }
    @Override public IBinder onBind(Intent i) { return endpoint.getBinder(); }
    @Override public void onTaskRemoved(Intent rootIntent) {
        requestStop(null);
        super.onTaskRemoved(rootIntent);
    }
    @Override public void onDestroy() {
        stopping = true;
        if (!worker.isShutdown()) worker.execute(() -> {
            try { drainRuntime(); }
            catch (Throwable e) { Log.e("R15Server", "Shutdown failed; retaining guard", e); }
        });
        worker.shutdown();
        super.onDestroy();
    }
}
