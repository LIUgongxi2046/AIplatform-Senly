import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ViewContext } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import { Pill } from "../../components/screen";
import { ApiError, type ApiClient } from "../../lib/api";
import {
  createAdminRole,
  createAdminUser,
  listAdminPermissions,
  listAdminRoles,
  listAdminUsers,
  updateAdminRole,
  updateAdminUser,
  type AdminRoleView,
  type AdminUserView,
  type PermissionDescriptor,
  type WorkbenchName,
} from "./admin-api";

const WORKBENCH_OPTIONS: { value: WorkbenchName; label: string }[] = [
  { value: "employee", label: "业务工作台" },
  { value: "developer", label: "开发工作台" },
  { value: "governance", label: "管理工作台" },
];

const WORKBENCH_LABEL: Record<WorkbenchName, string> = {
  employee: "业务工作台",
  developer: "开发工作台",
  governance: "管理工作台",
};

function isOptionalEndpointError(error: unknown): boolean {
  return error instanceof ApiError && [403, 404, 405].includes(error.status);
}

export function AdminUsersPanel({
  context,
  api,
  highlightPrincipalId,
}: {
  context: ViewContext;
  api: ApiClient;
  highlightPrincipalId?: string;
}) {
  const queryClient = useQueryClient();
  const [subject, setSubject] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [selectedRoleIds, setSelectedRoleIds] = useState<string[]>([]);
  const [editingUser, setEditingUser] = useState<AdminUserView | null>(null);
  const [editDisplayName, setEditDisplayName] = useState("");
  const [editRoleIds, setEditRoleIds] = useState<string[]>([]);
  const [editPassword, setEditPassword] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const adminEnabled = api.workbenchProfile !== null;
  const rolesQuery = useQuery({
    queryKey: ["admin-roles", context.environment_id, context.organization_id],
    enabled: adminEnabled,
    queryFn: ({ signal }) => listAdminRoles(api, signal),
    retry: false,
  });

  const usersQuery = useQuery({
    queryKey: ["admin-users", context.environment_id, context.organization_id],
    enabled: adminEnabled,
    queryFn: ({ signal }) => listAdminUsers(api, signal),
    retry: false,
  });

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["admin-users"] }),
      queryClient.invalidateQueries({ queryKey: ["admin-roles"] }),
      queryClient.invalidateQueries({ queryKey: ["session"] }),
    ]);
  };

  const createMutation = useMutation({
    mutationFn: () =>
      createAdminUser(
        api,
        {
          subject: subject.trim(),
          display_name: displayName.trim(),
          password,
          enabled: true,
          role_ids:
            selectedRoleIds.length > 0
              ? selectedRoleIds
              : rolesQuery.data?.[0]
                ? [rolesQuery.data[0].role_id]
                : [],
        },
        new AbortController().signal,
      ),
    onSuccess: async (created) => {
      setSubject("");
      setDisplayName("");
      setPassword("");
      setSelectedRoleIds([]);
      setFeedback(`已创建账号 ${created.subject} 并绑定 ${created.roles.map((r) => r.name).join("、")}`);
      await refresh();
    },
  });

  const updateMutation = useMutation({
    mutationFn: (payload: {
      principalId: string;
      expectedVersion: string;
      display_name?: string;
      role_ids?: string[];
      enabled?: boolean;
      password?: string;
    }) =>
      updateAdminUser(
        api,
        payload.principalId,
        {
          ...(payload.display_name !== undefined ? { display_name: payload.display_name } : {}),
          ...(payload.role_ids !== undefined ? { role_ids: payload.role_ids } : {}),
          ...(payload.enabled !== undefined ? { enabled: payload.enabled } : {}),
          ...(payload.password ? { password: payload.password } : {}),
          expected_version: payload.expectedVersion,
        },
        new AbortController().signal,
      ),
    onSuccess: async (updated) => {
      setEditingUser(null);
      setEditPassword("");
      setFeedback(`已更新账号 ${updated.subject} 权限配置（状态：${updated.enabled ? "启用" : "停用"}）`);
      await refresh();
    },
  });

  if (
    usersQuery.isError &&
    (isOptionalEndpointError(usersQuery.error) || usersQuery.error instanceof TypeError)
  ) {
    return null;
  }
  if (usersQuery.isLoading || rolesQuery.isLoading) {
    return (
      <section className="panel panel-pad section-space" aria-label="人员账号与角色权限管理">
        <h2>人员账号与角色权限管理</h2>
        <p className="caption">正在加载账号权限列表...</p>
      </section>
    );
  }
  if (!usersQuery.data || !rolesQuery.data) return null;

  const roles = rolesQuery.data;
  const users = usersQuery.data;
  const effectiveNewRoles =
    selectedRoleIds.length > 0
      ? selectedRoleIds
      : roles[0]
        ? [roles[0].role_id]
        : [];

  const toggleNewRole = (roleId: string) => {
    setSelectedRoleIds((prev) => {
      const base = prev.length > 0 ? prev : effectiveNewRoles;
      if (base.includes(roleId)) {
        return base.length > 1 ? base.filter((id) => id !== roleId) : base;
      }
      return [...base, roleId];
    });
  };

  const startEdit = (user: AdminUserView) => {
    setEditingUser(user);
    setEditDisplayName(user.display_name);
    setEditRoleIds(user.role_ids);
    setEditPassword("");
  };

  const toggleEditRole = (roleId: string) => {
    setEditRoleIds((prev) => {
      if (prev.includes(roleId)) {
        return prev.length > 1 ? prev.filter((id) => id !== roleId) : prev;
      }
      return [...prev, roleId];
    });
  };

  const handleCreate = (event: FormEvent) => {
    event.preventDefault();
    setFeedback(null);
    createMutation.mutate();
  };

  const handleEditSave = (event: FormEvent) => {
    event.preventDefault();
    if (!editingUser) return;
    setFeedback(null);
    updateMutation.mutate({
      principalId: editingUser.principal_id,
      expectedVersion: editingUser.version,
      display_name: editDisplayName.trim(),
      role_ids: editRoleIds,
      ...(editPassword.trim() ? { password: editPassword.trim() } : {}),
    });
  };

  return (
    <section className="panel panel-pad section-space" aria-label="人员账号与角色权限管理">
      <h2>人员账号与角色权限管理</h2>
      <p className="caption">支持新增人员账号、绑定单角色或多角色权限、快速启用或停用账号。多角色账号支持切换工作台，单角色账号登录后直接进入对应工作台。</p>
      {feedback && (
        <p className="permission-hint" role="status">
          {feedback}
        </p>
      )}
      {createMutation.isError && <ErrorPanel error={createMutation.error} />}
      {updateMutation.isError && <ErrorPanel error={updateMutation.error} />}

      <form className="inline-subpanel" onSubmit={handleCreate}>
        <h3>新增人员账号</h3>
        <div className="form-grid">
          <label className="field">
            <span>登录账号</span>
            <input
              aria-label="新增登录账号"
              placeholder="例如 zhangsan.ops"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>员工姓名</span>
            <input
              aria-label="新增员工姓名"
              placeholder="例如 张三"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>初始密码</span>
            <input
              aria-label="新增账号密码"
              type="password"
              minLength={6}
              placeholder="至少 6 位"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
        </div>
        <div className="section-space">
          <span className="caption">绑定角色（可多选，绑定多个跨工作台角色后可切换工作台）：</span>
          <div className="form-grid">
            {roles.map((role) => (
              <label key={role.role_id} className="field checkbox">
                <input
                  type="checkbox"
                  checked={effectiveNewRoles.includes(role.role_id)}
                  onChange={() => toggleNewRole(role.role_id)}
                />
                <span>
                  {role.name}（{role.workbenches.map((wb) => WORKBENCH_LABEL[wb]).join("/")}）
                </span>
              </label>
            ))}
          </div>
        </div>
        <div className="actions section-space">
          <button className="button primary" type="submit" disabled={createMutation.isPending}>
            {createMutation.isPending ? "创建中..." : "创建人员账号"}
          </button>
        </div>
      </form>

      {editingUser && (
        <form className="inline-subpanel" onSubmit={handleEditSave}>
          <h3>编辑账号权限 · {editingUser.subject}</h3>
          <div className="form-grid">
            <label className="field">
              <span>员工姓名</span>
              <input
                aria-label="编辑员工姓名"
                value={editDisplayName}
                onChange={(e) => setEditDisplayName(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>重置密码（可选）</span>
              <input
                aria-label="重置账号密码"
                type="password"
                minLength={6}
                placeholder="留空则保持原密码"
                value={editPassword}
                onChange={(e) => setEditPassword(e.target.value)}
              />
            </label>
          </div>
          <div className="section-space">
            <span className="caption">绑定角色：</span>
            <div className="form-grid">
              {roles.map((role) => (
                <label key={role.role_id} className="field checkbox">
                  <input
                    type="checkbox"
                    checked={editRoleIds.includes(role.role_id)}
                    onChange={() => toggleEditRole(role.role_id)}
                  />
                  <span>
                    {role.name}（{role.workbenches.map((wb) => WORKBENCH_LABEL[wb]).join("/")}）
                  </span>
                </label>
              ))}
            </div>
          </div>
          <div className="actions section-space">
            <button className="button primary" type="submit" disabled={updateMutation.isPending}>
              {updateMutation.isPending ? "保存中..." : "保存账号修改"}
            </button>
            <button
              className="button"
              type="button"
              onClick={() => setEditingUser(null)}
            >
              取消编辑
            </button>
          </div>
        </form>
      )}

      <div className="table-wrap panel-subtable">
        <table>
          <caption>已配置登录账号与角色绑定</caption>
          <thead>
            <tr>
              <th scope="col">登录账号</th>
              <th scope="col">姓名</th>
              <th scope="col">绑定角色</th>
              <th scope="col">可用工作台</th>
              <th scope="col">工作台切换</th>
              <th scope="col">状态</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr
                key={u.principal_id}
                data-highlighted={highlightPrincipalId === u.principal_id ? "true" : undefined}
              >
                <td>{u.subject}</td>
                <td>{u.display_name}</td>
                <td>{u.roles.map((r) => r.name).join("、") || "未分配"}</td>
                <td>{u.allowed_workbenches.map((wb) => WORKBENCH_LABEL[wb]).join("、")}</td>
                <td>{u.is_multi_role ? "支持切换" : "固定单一工作台"}</td>
                <td>
                  <Pill value={u.enabled ? "启用" : "停用"} />
                </td>
                <td>
                  <div className="actions">
                    <button
                      className="button"
                      type="button"
                      onClick={() => startEdit(u)}
                    >
                      编辑角色
                    </button>
                    <button
                      className="button"
                      type="button"
                      disabled={updateMutation.isPending}
                      onClick={() =>
                        updateMutation.mutate({
                          principalId: u.principal_id,
                          expectedVersion: u.version,
                          enabled: !u.enabled,
                        })
                      }
                    >
                      {u.enabled ? "停用" : "启用"}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function AdminRolesPanel({
  context,
  api,
}: {
  context: ViewContext;
  api: ApiClient;
}) {
  const queryClient = useQueryClient();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [workbenches, setWorkbenches] = useState<WorkbenchName[]>(["employee"]);
  const [selectedActions, setSelectedActions] = useState<string[]>([
    "application.run",
    "application.read",
    "conversation.read",
    "conversation.write",
    "knowledge.read",
  ]);
  const [editingRole, setEditingRole] = useState<AdminRoleView | null>(null);
  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editWorkbenches, setEditWorkbenches] = useState<WorkbenchName[]>(["employee"]);
  const [editActions, setEditActions] = useState<string[]>([]);
  const [feedback, setFeedback] = useState<string | null>(null);

  const adminEnabled = api.workbenchProfile !== null;
  const rolesQuery = useQuery({
    queryKey: ["admin-roles", context.environment_id, context.organization_id],
    enabled: adminEnabled,
    queryFn: ({ signal }) => listAdminRoles(api, signal),
    retry: false,
  });

  const permissionsQuery = useQuery({
    queryKey: ["admin-permissions", context.environment_id, context.organization_id],
    enabled: adminEnabled,
    queryFn: ({ signal }) => listAdminPermissions(api, signal),
    retry: false,
  });

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["admin-roles"] }),
      queryClient.invalidateQueries({ queryKey: ["admin-users"] }),
      queryClient.invalidateQueries({ queryKey: ["session"] }),
    ]);
  };

  const createRoleMutation = useMutation({
    mutationFn: () =>
      createAdminRole(
        api,
        {
          code: code.trim(),
          name: name.trim(),
          description: description.trim(),
          workbenches,
          actions: selectedActions,
        },
        new AbortController().signal,
      ),
    onSuccess: async (created) => {
      setCode("");
      setName("");
      setDescription("");
      setFeedback(`已创建角色 ${created.name}（${created.code}）`);
      await refresh();
    },
  });

  const updateRoleMutation = useMutation({
    mutationFn: () => {
      if (!editingRole) throw new Error("未选中待编辑角色");
      return updateAdminRole(
        api,
        editingRole.role_id,
        {
          name: editName.trim(),
          description: editDesc.trim(),
          workbenches: editWorkbenches,
          actions: editActions,
          expected_version: editingRole.version,
        },
        new AbortController().signal,
      );
    },
    onSuccess: async (updated) => {
      setEditingRole(null);
      setFeedback(`已更新角色 ${updated.name}，并同步全部关联账号授权`);
      await refresh();
    },
  });

  if (
    rolesQuery.isError &&
    (isOptionalEndpointError(rolesQuery.error) || rolesQuery.error instanceof TypeError)
  ) {
    return null;
  }
  if (rolesQuery.isLoading || permissionsQuery.isLoading) {
    return (
      <section className="panel panel-pad section-space" aria-label="角色与权限集合配置">
        <h2>角色与权限集合配置</h2>
        <p className="caption">正在加载角色与权限目录...</p>
      </section>
    );
  }
  if (!rolesQuery.data || !permissionsQuery.data) return null;

  const roles = rolesQuery.data;
  const permissions = permissionsQuery.data;
  const byCategory = permissions.reduce<Record<string, PermissionDescriptor[]>>((acc, item) => {
    acc[item.category] = [...(acc[item.category] ?? []), item];
    return acc;
  }, {});

  const toggleItem = <T extends string>(list: T[], val: T, minOne: boolean): T[] => {
    if (list.includes(val)) {
      if (minOne && list.length <= 1) return list;
      return list.filter((item) => item !== val);
    }
    return [...list, val];
  };

  const beginEditRole = (role: AdminRoleView) => {
    setEditingRole(role);
    setEditName(role.name);
    setEditDesc(role.description);
    setEditWorkbenches(role.workbenches);
    setEditActions(role.actions);
  };

  return (
    <section className="panel panel-pad section-space" aria-label="角色与权限集合配置">
      <h2>角色与权限集合配置</h2>
      <p className="caption">为角色绑定允许访问的工作台与细粒度动作权限，修改后自动同步绑定该角色的员工会话权限。</p>
      {feedback && (
        <p className="permission-hint" role="status">
          {feedback}
        </p>
      )}
      {createRoleMutation.isError && <ErrorPanel error={createRoleMutation.error} />}
      {updateRoleMutation.isError && <ErrorPanel error={updateRoleMutation.error} />}

      <form
        className="inline-subpanel"
        onSubmit={(e) => {
          e.preventDefault();
          setFeedback(null);
          createRoleMutation.mutate();
        }}
      >
        <h3>新增自定义角色</h3>
        <div className="form-grid">
          <label className="field">
            <span>角色编码</span>
            <input
              aria-label="新增角色编码"
              placeholder="例如 audit-operator"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>角色名称</span>
            <input
              aria-label="新增角色名称"
              placeholder="例如 审计专员"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>职责说明</span>
            <input
              aria-label="新增角色说明"
              placeholder="简要说明适用岗位与权责"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>
        </div>
        <div className="section-space">
          <span className="caption">允许访问工作台：</span>
          <div className="form-grid">
            {WORKBENCH_OPTIONS.map((opt) => (
              <label key={opt.value} className="field checkbox">
                <input
                  type="checkbox"
                  checked={workbenches.includes(opt.value)}
                  onChange={() => setWorkbenches((prev) => toggleItem(prev, opt.value, true))}
                />
                <span>{opt.label}</span>
              </label>
            ))}
          </div>
        </div>
        <div className="section-space">
          <span className="caption">动作权限选择（{selectedActions.length} 项）：</span>
          {Object.entries(byCategory).map(([category, items]) => (
            <div key={category} className="section-space">
              <strong>{category}</strong>
              <div className="form-grid">
                {items.map((perm) => (
                  <label key={perm.action} className="field checkbox">
                    <input
                      type="checkbox"
                      checked={selectedActions.includes(perm.action)}
                      onChange={() =>
                        setSelectedActions((prev) => toggleItem(prev, perm.action, false))
                      }
                    />
                    <span>
                      {perm.label} ({perm.action})
                    </span>
                  </label>
                ))}
              </div>
            </div>
          ))}
        </div>
        <div className="actions section-space">
          <button className="button primary" type="submit" disabled={createRoleMutation.isPending}>
            {createRoleMutation.isPending ? "保存中..." : "创建角色"}
          </button>
        </div>
      </form>

      {editingRole && (
        <form
          className="inline-subpanel"
          onSubmit={(e) => {
            e.preventDefault();
            setFeedback(null);
            updateRoleMutation.mutate();
          }}
        >
          <h3>编辑角色 · {editingRole.name} ({editingRole.code})</h3>
          <div className="form-grid">
            <label className="field">
              <span>角色名称</span>
              <input
                aria-label="编辑角色名称"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>职责说明</span>
              <input
                aria-label="编辑角色说明"
                value={editDesc}
                onChange={(e) => setEditDesc(e.target.value)}
              />
            </label>
          </div>
          <div className="section-space">
            <span className="caption">允许访问工作台：</span>
            <div className="form-grid">
              {WORKBENCH_OPTIONS.map((opt) => (
                <label key={opt.value} className="field checkbox">
                  <input
                    type="checkbox"
                    checked={editWorkbenches.includes(opt.value)}
                    onChange={() =>
                      setEditWorkbenches((prev) => toggleItem(prev, opt.value, true))
                    }
                  />
                  <span>{opt.label}</span>
                </label>
              ))}
            </div>
          </div>
          <div className="section-space">
            <span className="caption">动作权限选择（{editActions.length} 项）：</span>
            {Object.entries(byCategory).map(([category, items]) => (
              <div key={category} className="section-space">
                <strong>{category}</strong>
                <div className="form-grid">
                  {items.map((perm) => (
                    <label key={perm.action} className="field checkbox">
                      <input
                        type="checkbox"
                        checked={editActions.includes(perm.action)}
                        onChange={() =>
                          setEditActions((prev) => toggleItem(prev, perm.action, false))
                        }
                      />
                      <span>
                        {perm.label} ({perm.action})
                      </span>
                    </label>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <div className="actions section-space">
            <button className="button primary" type="submit" disabled={updateRoleMutation.isPending}>
              {updateRoleMutation.isPending ? "保存中..." : "保存角色权限"}
            </button>
            <button className="button" type="button" onClick={() => setEditingRole(null)}>
              取消
            </button>
          </div>
        </form>
      )}

      <div className="table-wrap panel-subtable">
        <table>
          <caption>系统与自定义角色目录</caption>
          <thead>
            <tr>
              <th scope="col">角色编码</th>
              <th scope="col">角色名称</th>
              <th scope="col">可用工作台</th>
              <th scope="col">已授权限数</th>
              <th scope="col">类型</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            {roles.map((r) => (
              <tr key={r.role_id}>
                <td>{r.code}</td>
                <td>{r.name}</td>
                <td>{r.workbenches.map((wb) => WORKBENCH_LABEL[wb]).join("、")}</td>
                <td>{r.actions.length} 项</td>
                <td>{r.is_builtin ? "内置角色" : "自定义角色"}</td>
                <td>
                  <button className="button" type="button" onClick={() => beginEditRole(r)}>
                    配置权限
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
