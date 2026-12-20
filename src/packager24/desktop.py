"""Tkinter desktop GUI for BH2018 launched by BH-LOCRENASCI-Builder."""
import datetime
import sys
import threading
from pathlib import Path

from .build import DONOR_REFERENCE_SHA, SEA_REFERENCE_SHA, build
from .desktop_runtime import TITLE, check_settings, load_settings, save_settings


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, ttk

    base = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
    settings = load_settings(base)

    root = tk.Tk()
    root.title(TITLE)
    root.geometry("880x680")

    ttk.Label(root, text=TITLE, font=("Microsoft YaHei UI", 16, "bold")).pack(pady=(12, 4))
    ttk.Label(
        root,
        text="选择四项输入和目标架构。全部构建会生成两个 APK 和一份 client-videos-24.zip。",
    ).pack(pady=(0, 8))

    form = ttk.Frame(root, padding=10)
    form.pack(fill="x")

    vars_map = {k: tk.StringVar(value=settings.get(k, "")) for k in ("sea_xapk", "donor_apk", "resources7x", "supplements", "output", "keystore")}

    rows = [
        ("sea_xapk", "① 东南亚服 2.4 主包 (XAPK)", "file", [("XAPK/APK", "*.xapk *.apk *.zip"), ("全部", "*.*")], f"参考 SHA-256: {SEA_REFERENCE_SHA[:16]}..."),
        ("donor_apk", "② 国服体验版 2.4 参考客户端 (APK)", "file", [("APK", "*.apk"), ("全部", "*.*")], f"非完整 2.4 · 参考 SHA-256: {DONOR_REFERENCE_SHA[:16]}..."),
        ("resources7x", "③ 7.x PC 资源目录 (StreamingAssets)", "dir", None, "需直接包含 Video/ 文件夹"),
        ("supplements", "④ 2018 补充资源包 (Supplements ZIP)", "file", [("ZIP", "*.zip"), ("全部", "*.*")], "含 16 个舰桥摸头包 + 海报图标 + 16 段缺失 CG"),
        ("output", "输出目录（自动建子目录）", "dir", None, "生成 APK 与 client-videos-24.zip"),
        ("keystore", "签名密钥（留空自动生成并复用）", "file", [("Keystore", "*.jks *.p12 *.keystore"), ("全部", "*.*")], "默认保存于 user-data/keys/bh2018-release.jks"),
    ]

    for idx, (key, label, mode, ftypes, hint) in enumerate(rows):
        ttk.Label(form, text=label).grid(row=idx * 2, column=0, sticky="w", padx=4, pady=(4, 0))
        ttk.Entry(form, textvariable=vars_map[key], width=62).grid(row=idx * 2, column=1, sticky="ew", padx=4, pady=(4, 0))

        def _pick(k=key, m=mode, ft=ftypes):
            val = filedialog.askdirectory() if m == "dir" else filedialog.askopenfilename(filetypes=ft)
            if val:
                vars_map[k].set(val)

        ttk.Button(form, text="浏览…", command=_pick).grid(row=idx * 2, column=2, padx=4, pady=(4, 0))
        ttk.Label(form, text=hint, foreground="#666666", font=("Microsoft YaHei UI", 8)).grid(
            row=idx * 2 + 1, column=1, sticky="w", padx=4, pady=(0, 2)
        )
    form.columnconfigure(1, weight=1)

    options = ttk.Frame(root)
    options.pack(fill="x", padx=14, pady=3)
    ttk.Label(options, text="构建目标").pack(side="left", padx=(0,16))
    vars_map["abi"] = tk.StringVar(value=settings.get("abi", "armeabi-v7a"))
    choices = []
    for label, value in (("A32 手机", "armeabi-v7a"), ("X86 模拟器", "x86"), ("全部构建", "all")):
        button = ttk.Radiobutton(options, text=label, variable=vars_map["abi"], value=value)
        button.pack(side="left", padx=(0,20))
        choices.append(button)

    log_box = scrolledtext.ScrolledText(root, height=12, state="disabled")
    log_box.pack(fill="both", expand=True, padx=12, pady=8)

    def append_log(msg: str):
        def _do():
            log_box.configure(state="normal")
            log_box.insert("end", msg + "\n")
            log_box.see("end")
            log_box.configure(state="disabled")
        root.after(0, _do)

    btn_frame = ttk.Frame(root)
    btn_frame.pack(pady=(0, 12))
    run_btn = ttk.Button(btn_frame, text="开始构建 APK + 视频资源包")
    run_btn.pack()

    def start_build():
        cur = {**settings, **{k: v.get().strip() for k, v in vars_map.items()}}
        try:
            checked = check_settings(cur)
        except Exception as exc:
            messagebox.showerror("输入校验未通过", str(exc), parent=root)
            return
        save_settings(base, cur)
        stamp = datetime.datetime.now().strftime("B24-%Y%m%d-%H%M%S-%f")
        out_dir = checked["output"] / stamp
        for button in [run_btn, *choices]:
            button.configure(state="disabled")
        append_log(f"=== 开始构建：{out_dir} ===")

        def worker():
            try:
                receipt = build(
                    abi=checked["abi"],
                    sea_xapk=checked["sea_xapk"],
                    donor_apk=checked["donor_apk"],
                    resources7x=checked["resources7x"],
                    supplements=checked["supplements"],
                    tools_dir=checked["tools"],
                    output_dir=out_dir,
                    keys_dir=base / "user-data/keys",
                    keystore=checked["keystore"],
                    key_alias=checked["key_alias"],
                    progress=append_log,
                )
                names = ([row["apk"] for row in receipt["targets"].values()]
                         if "targets" in receipt else [receipt["apk"]])
                output_text = "\n".join(str(out_dir / n) for n in names + [receipt["external_pack"]])
                root.after(
                    0,
                    lambda: messagebox.showinfo(
                        "构建完成",
                        "已生成以下文件\n" + output_text,
                        parent=root,
                    ),
                )
            except Exception as exc:
                append_log(f"[错误] {exc}")
                root.after(0, lambda error=str(exc): messagebox.showerror("构建失败", error, parent=root))
            finally:
                for button in [run_btn, *choices]:
                    root.after(0, lambda b=button: b.configure(state="normal"))

        threading.Thread(target=worker, daemon=True).start()

    run_btn.configure(command=start_build)
    root.mainloop()
