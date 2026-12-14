# BH2018 外部补充资源包格式

从 [B24 最新发布](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest) 下载 `BH2018-LOCRENASCI-B24-Supplements-*.zip`，用同页的 `SHA256SUMS.txt` 校验。主包与补充包的版本号可以不同。

补充资源包独立于开源源码分发，根目录必须包含 `supplements.json`（`schema: 1`, `kind: "bh2018-locrenasci-external-supplements"`）及逐文件字节大小与 SHA-256：

```text
supplements.json
gal_asb/manifest.json
gal_asb/entities/avatar/*_gal_*.unity3d          (16 个 Unity 5.6.4p4 舰桥摸头包)
images/launcher/app-icon.png                     (APK 图标)
images/announcement/announcement.png             (公告头图)
images/bridge/bridge1.png                        (舰桥轮播图 1)
images/bridge/bridge2.jpg                        (舰桥轮播图 2)
images/supply/E01.png .. E11.png, P01.png .. P14.png (25 张补给海报)
ui/launcher-hero-bg.png                          (启动页头图)
ui/artwork.zip                                   (内建 GM/编辑界面基础图库)
ui/prototype-data.json
ui/story-data.json
videos/<16 段补充 CG>.mp4
```
