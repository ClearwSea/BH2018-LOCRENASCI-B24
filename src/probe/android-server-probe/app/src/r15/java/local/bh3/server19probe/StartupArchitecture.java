package local.bh3.server19probe;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.os.Build;
import android.os.Process;
import android.widget.Toast;
import java.io.File;
import android.content.SharedPreferences;
import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

final class StartupArchitecture {
    private static final String[] LIBS = {"libil2cpp.so", "libunity.so", "libchaquopy_java.so", "libpython3.11.so"};

    // The merged B24 game is a single APK. Only inspect the selected target:
    // legacy ARM builds may retain unused x86 game libraries without a Python host.
    private static AbiCheck.Result inspect(Activity activity) throws IOException {
        String target = LauncherScreen.TARGET;
        try (ZipFile apk = new ZipFile(activity.getApplicationInfo().sourceDir)) {
            for (String name : LIBS) {
                ZipEntry entry = apk.getEntry("lib/" + target + "/" + name);
                if (entry == null) return AbiCheck.Result.BAD_PACKAGE;
                try (InputStream in = apk.getInputStream(entry)) {
                    if (!target.equals(AbiCheck.elf(in))) return AbiCheck.Result.BAD_PACKAGE;
                }
            }
            if (apk.getEntry("assets/chaquopy/stdlib-" + target + ".imy") == null
                    || apk.getEntry("assets/chaquopy/bootstrap-native/" + target + "/java/chaquopy.so") == null)
                return AbiCheck.Result.BAD_PACKAGE;
        }
        return classify();
    }

    private static String read(String name) {
        try (java.io.BufferedReader r = new java.io.BufferedReader(
                new java.io.FileReader("/sys/devices/system/cpu/" + name))) {
            String line = r.readLine();
            return line == null ? "" : line.trim();
        } catch (Exception ignored) { return null; }
    }

    private static String soc() {
        return (Build.VERSION.SDK_INT >= 31 ? Build.SOC_MODEL + " " : "") + Build.HARDWARE + " " + Build.BOARD;
    }

    private static boolean tango() {
        try {
            return new File("/system_ext/bin/tango_translator").isFile()
                    || new File("/system/bin/tango_translator").isFile();
        } catch (SecurityException ignored) { return false; }
    }

    private static int cores() {
        return AbiCheck.coverage(read("aarch32_el0"), read("possible"));
    }

    private static AbiCheck.Result classify() {
        return AbiCheck.decide(LauncherScreen.TARGET, Build.SUPPORTED_ABIS, Process.is64Bit(),
                soc(), cores(), tango());
    }

    private static SharedPreferences prefs(Activity a) {
        return a.getSharedPreferences("startup_compat", Context.MODE_PRIVATE);
    }

    private static String key(AbiCheck.Result r) {
        return Build.DEVICE + "/" + soc() + "/" + Build.VERSION.SDK_INT + "/" + LauncherScreen.TARGET
                + "/" + r + "/" + Arrays.toString(Build.SUPPORTED_ABIS) + "/" + tango() + "/" + Process.is64Bit();
    }

    private static String pending;
    private static String token;
    private static AbiCheck.Result last;

    static AbiCheck.Result check(Activity a) {
        pending = token = null;
        try { last = inspect(a); }
        catch (IOException | RuntimeException e) { last = AbiCheck.Result.UNKNOWN; }
        boolean remembered = last != AbiCheck.Result.BAD_PACKAGE && key(last).equals(prefs(a).getString("accepted",""));
        android.util.Log.i("B24Abi", details(last) + " remembered=" + remembered);
        return remembered ? AbiCheck.Result.OK : last;
    }

    static void launch(Activity a) {
        if (pending == null) return;
        try {
            token = java.util.UUID.randomUUID().toString();
            try (java.io.FileOutputStream out = a.openFileOutput("abi.pending", Context.MODE_PRIVATE)) {
                out.write(token.getBytes("US-ASCII"));
            }
        } catch (Exception ignored) { token = null; }
    }

    // Only remember a live login while the game window is in the foreground.
    static void resumed(Activity a) {
        if (token == null) return;
        final String id = token;
        final android.view.View view = a.getWindow().getDecorView();
        view.postDelayed(new Runnable() {
            int remaining = 300;
            public void run() {
                if (!id.equals(token) || a.isFinishing() || a.isDestroyed()) return;
                File marker = new File(a.getFilesDir(), "abi.live");
                if (a.hasWindowFocus() && marker.isFile()) {
                    try (java.io.BufferedReader in = new java.io.BufferedReader(new java.io.FileReader(marker))) {
                        if (id.equals(in.readLine())) {
                            prefs(a).edit().putString("accepted", pending).apply();
                            token = pending = null;
                            a.deleteFile("abi.pending");
                            a.deleteFile("abi.live");
                            android.util.Log.i("B24Abi","Live login confirmed");
                            return;
                        }
                    } catch (IOException ignored) { }
                }
                if (--remaining > 0) view.postDelayed(this, 2000);
            }
        }, 2000);
    }

    private static String details(AbiCheck.Result r) {
        return LauncherScreen.DISPLAY_VERSION + " / " + Build.MODEL + " / Android " + Build.VERSION.RELEASE
                + "\n" + soc() + " / " + Arrays.toString(Build.SUPPORTED_ABIS)
                + "\n进程 " + (Process.is64Bit() ? "64" : "32") + " bit / " + r
                + "\nA32 核心范围 " + new String[]{"未知","无","部分","全部"}[cores()+1]
                + " / Tango 组件" + (tango() ? "可见" : "未确认");
    }

    static void info(Activity a, boolean idle) {
        AlertDialog.Builder b = new AlertDialog.Builder(a).setTitle("设备兼容性信息").setMessage(details(last))
                .setNegativeButton("关闭", null);
        if (idle) b.setPositiveButton("重新检测", (d,w) -> {
            prefs(a).edit().remove("accepted").apply();
            a.recreate();
        });
        copy(a,b);
    }

    private static void copy(Activity a, AlertDialog.Builder b) {
        AlertDialog dialog = b.setNeutralButton("复制设备信息",null).show();
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(v -> {
            ClipboardManager clipboard = (ClipboardManager) a.getSystemService(Context.CLIPBOARD_SERVICE);
            clipboard.setPrimaryClip(ClipData.newPlainText("B24", details(last)));
            Toast.makeText(a, "已复制设备信息", Toast.LENGTH_SHORT).show();
        });
    }

    static void explain(Activity a, AbiCheck.Result result, Runnable proceed, Runnable export) {
        boolean partial = result == AbiCheck.Result.PARTIAL;
        boolean bad = result == AbiCheck.Result.BAD_PACKAGE;
        String message;
        switch (result) {
            case WRONG_X86: message = "手机建议安装 [A32] 版。"; break;
            case NO_32: message = "系统未声明对应的 32 位运行环境。没有兼容转译支持时游戏无法启动。"; break;
            case WRONG_ARM: message = "当前模拟器建议安装 [X86] 版。"; break;
            case PARTIAL: message = "此设备可能只有部分 CPU 核心能运行 32 位游戏，性能可能受限。确认后不再提醒。"; break;
            case RISK: message = "部分新款麒麟或天玑设备运行 32 位游戏时可能闪退、卡死或黑屏，即使有转译层也可能发生。"; break;
            case TRANSLATED: message = (tango() ? "检测到 Tango 组件。" : "游戏可能依赖系统转译。") + "实际兼容性以游戏运行情况为准。"; break;
            case BAD_PACKAGE: message = "安装包内缺少必要组件或架构异常，请重新构建安装。"; break;
            default: message = "暂时无法确认 32 位运行环境，系统可能提供转译支持。";
        }
        if (!partial && !bad) message += "\n可继续尝试，成功登录并稳定连接后不再提醒。";
        if (bad || result == AbiCheck.Result.WRONG_ARM || result == AbiCheck.Result.WRONG_X86)
            message += "\n换包前请先备份存档，勿直接卸载或清除数据。";
        AlertDialog.Builder b = new AlertDialog.Builder(a).setTitle(bad ? "安装包异常" : partial ? "性能提示" : "启动兼容性提示")
                .setMessage(LauncherScreen.DISPLAY_VERSION + "\n\n" + message)
                .setCancelable(false).setNegativeButton("退出", (d,w) -> a.finish());
        if (!bad) b.setPositiveButton(partial ? "我知道了，继续启动" : "继续尝试", (d,w) -> {
            if (partial) prefs(a).edit().putString("accepted",key(result)).apply();
            else pending = key(result);
            proceed.run();
        });
        else if (export != null) b.setPositiveButton("导出存档", (d,w) -> export.run());
        copy(a,b);
    }
}
