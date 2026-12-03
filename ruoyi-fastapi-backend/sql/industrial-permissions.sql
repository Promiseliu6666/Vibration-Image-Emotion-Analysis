-- Optional permission catalog for MySQL and PostgreSQL.
-- Run once against the existing platform DB, then grant permissions in role management.
-- Does not grant rights to existing roles and does not change any business table.
BEGIN;
INSERT INTO sys_menu(menu_name,parent_id,order_num,path,menu_type,visible,status,perms,create_by,create_time,remark)
SELECT '工业工序权限',0,20,'industrial-authorizations','M','1','0','','admin',CURRENT_TIMESTAMP,'工业工序权限分组；页面由前端固定路由提供'
WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE path='industrial-authorizations');

INSERT INTO sys_menu(menu_name,parent_id,order_num,path,menu_type,visible,status,perms,create_by,create_time)
SELECT '查看工序与事件', (SELECT MIN(menu_id) FROM sys_menu WHERE path='industrial-authorizations'),1,'#','F','1','0','industrial:process:list','admin',CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE perms='industrial:process:list');
INSERT INTO sys_menu(menu_name,parent_id,order_num,path,menu_type,visible,status,perms,create_by,create_time)
SELECT '维护工序与绑定', (SELECT MIN(menu_id) FROM sys_menu WHERE path='industrial-authorizations'),2,'#','F','1','0','industrial:process:edit','admin',CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE perms='industrial:process:edit');
INSERT INTO sys_menu(menu_name,parent_id,order_num,path,menu_type,visible,status,perms,create_by,create_time)
SELECT '登记与处理事件', (SELECT MIN(menu_id) FROM sys_menu WHERE path='industrial-authorizations'),3,'#','F','1','0','industrial:event:handle','admin',CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE perms='industrial:event:handle');
INSERT INTO sys_menu(menu_name,parent_id,order_num,path,menu_type,visible,status,perms,create_by,create_time)
SELECT '复核工序事件', (SELECT MIN(menu_id) FROM sys_menu WHERE path='industrial-authorizations'),4,'#','F','1','0','industrial:event:review','admin',CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE perms='industrial:event:review');
COMMIT;
