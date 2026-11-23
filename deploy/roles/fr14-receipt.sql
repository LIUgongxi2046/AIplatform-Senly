-- FR14 身份窗口消费授权效果回执所需权限
-- 适用于 FR14 独立实例（senly_fr14_identity 角色已由 FR14 角色准备脚本创建）
GRANT SELECT, INSERT ON identity.effect_receipt TO senly_fr14_identity;
GRANT SELECT ON identity.effect_receipt_legacy TO senly_fr14_identity;
