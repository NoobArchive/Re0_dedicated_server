-- -*- coding: utf8 -*-
-- default为默认，必须存在
-- bOpen 是否开启分享 true开启，false关闭(会隐藏游戏中分享相关的界面)
-- szPageUrl分享页面(可获得：userid,channel)
-- szImageUrl分享的图片
-- szCreateImageUrl分享图片(可获得：nModeType,nScore,nRank,nHonor,nMinute,nSecond)
-- 额外规则，当bShareLink为false时，只分享szImageUrl，并且分享成功后获得分享币
--     szImageUrl (生成静态分享图片的页面为share_image2.php，且需要带上?shopname参数，如"?shopname=请到妙趣应用中心下载"，
--     完整的例如：http://fsj.mqgamer.com/share_image2.php?shopname=请到妙趣应用中心下载
--t["default"] = { bOpen = true, szCreateImageUrl = "", bShareLink = false, szPageUrl = "", szImageUrl = "" }

--start table
local t = g_data_channel_share or {}
t["default"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["chjyww"] = { bOpen = true, szPageUrl = "http://fsj.mqgamer.com/public/index.php", bShareLink = true, szImageUrl = "http://fsj.mqgamer.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://fsj.mqgamer.com/share_image.php" }
t["ww9e"] = { bOpen = true, szPageUrl = "http://fsj.mqgamer.com/public/index.php", bShareLink = false, szImageUrl = "http://fsj.mqgamer.com/share_image2.php?shopname=请到妙趣应用中心下载", szCreateImageUrl = "http://fsj.mqgamer.com/share_image.php" }
t["gwtst"] = { bOpen = true, szPageUrl = "http://fsj.mqgamer.com/public/index.php", bShareLink = true, szImageUrl = "http://fsj.mqgamer.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://fsj.mqgamer.com/share_image.php" }
t["gwdemo"] = { bOpen = true, szPageUrl = "http://fsj.mqgamer.com/public/index.php", bShareLink = true, szImageUrl = "http://fsj.mqgamer.com/public/index/image/ShareImg.jpg?shopname=自家小店", szCreateImageUrl = "http://fsj.mqgamer.com/share_image.php" }
t["gw9e"] = { bOpen = true, szPageUrl = "http://fsj.mqgamer.com/public/index.php", bShareLink = true, szImageUrl = "http://fsj.mqgamer.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://fsj.mqgamer.com/share_image.php" }
t["taptap"] = { bOpen = true, szPageUrl = "http://fsj.mqgamer.com/public/index.php", bShareLink = true, szImageUrl = "http://fsj.mqgamer.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://fsj.mqgamer.com/share_image.php" }
t["hykb"] = { bOpen = true, szPageUrl = "http://fsj.mqgamer.com/public/index.php", bShareLink = true, szImageUrl = "http://fsj.mqgamer.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://fsj.mqgamer.com/share_image.php" }
t["fsjgwios"] = { bOpen = true, szPageUrl = "http://fsj.mqgamer.com/public/index.php", bShareLink = true, szImageUrl = "http://fsj.mqgamer.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://fsj.mqgamer.com/share_image.php" }
t["snda"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["sndagwios"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["huawei"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["meizu"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["jinli"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["oppo"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["yyb"] = { bOpen = false, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["qihu360"] = { bOpen = false, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["muzhiwan"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["bilibili"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["kkmh"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["coolpad"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["xiaomi"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["uc"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["douyu"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["m4399"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["lenovo"] = { bOpen = true, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["vivo"] = { bOpen = false, szPageUrl = "http://share.fsj.sdo.com/public/index.php", bShareLink = true, szImageUrl = "http://share.fsj.sdo.com/public/index/image/ShareImg.jpg", szCreateImageUrl = "http://share.fsj.sdo.com/share_image.php" }
t["sndare0"] = { bOpen = true, szPageUrl = "http://maimai.sega.jp", bShareLink = true, szImageUrl = "http://res.fsj.mqgamer.com/avatar.jpg", szCreateImageUrl = "http://res.fsj.mqgamer.com/avatar.jpg" }
t["bilibilire0"] = { bOpen = true, szPageUrl = "http://maimai.sega.jp", bShareLink = true, szImageUrl = "http://res.fsj.mqgamer.com/avatar.jpg", szCreateImageUrl = "http://res.fsj.mqgamer.com/avatar.jpg" }





g_data_channel_share = t
--end table

local dict_headers = {}

if InitTableDict ~= nil then
	InitTableDict( g_data_channel_share, dict_headers )
end

if OnTableLoadFinished ~= nil then
	OnTableLoadFinished( "channel_share", g_data_channel_share )
end
