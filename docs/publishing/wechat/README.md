# 公众号资料

本目录保留[无侧栏版产品说明书](Senly_产品功能说明书_无侧栏版.html)、排版脚本和已生成的图文素材。产品文档入口见[标准版说明书](../../Senly_产品功能说明书.html)。

在本目录执行 `python3 weixin_build.py`，从无侧栏版说明书生成文章和图片 JSON。生成文件为 `weixin_articles.json` 和 `weixin_images.json`。

`weixin_push.py` 读取同目录素材，通过公众号接口上传图片并创建草稿。执行上传前需具备该公众号的授权及凭据。发布用凭据通过环境变量提供，详情见[安全说明](../../../SECURITY.md)。
