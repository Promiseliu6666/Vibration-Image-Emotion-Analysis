-- Optional, idempotent permission catalog for the existing MySQL/PostgreSQL menu schema.
-- Admin retains *:*:*; this script does not grant rights to existing ordinary roles.
BEGIN;
INSERT INTO sys_menu(menu_name,parent_id,order_num,path,menu_type,visible,status,perms,create_by,create_time,remark)
SELECT '工程知识库权限',0,21,'knowledge-authorizations','M','1','0','','admin',CURRENT_TIMESTAMP,'资料管理与问答权限；设备MCP权限由本机接入配置限定'
WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE path='knowledge-authorizations');
INSERT INTO sys_menu(menu_name,parent_id,order_num,path,menu_type,visible,status,perms,create_by,create_time)
SELECT '知识检索与问答验证',(SELECT MIN(menu_id) FROM sys_menu WHERE path='knowledge-authorizations'),1,'#','F','1','0','knowledge:ask','admin',CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE perms='knowledge:ask');
INSERT INTO sys_menu(menu_name,parent_id,order_num,path,menu_type,visible,status,perms,create_by,create_time)
SELECT '知识资料上传审核管理',(SELECT MIN(menu_id) FROM sys_menu WHERE path='knowledge-authorizations'),2,'#','F','1','0','knowledge:manage','admin',CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE perms='knowledge:manage');
COMMIT;
