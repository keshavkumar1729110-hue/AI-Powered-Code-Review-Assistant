"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Shield, UserPlus } from "lucide-react";

import { AppShell } from "@/components/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  ApiClientError,
  AuditLogItem,
  OrgMemberItem,
  OrgRole,
  sentinelApi,
} from "@/services/api";

export default function SettingsPage() {
  const [members, setMembers] = useState<OrgMemberItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [auditNotice, setAuditNotice] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<OrgRole>("member");
  const [newOrgName, setNewOrgName] = useState("");

  const loadSettingsData = useCallback(async () => {
    setLoading(true);
    setError(null);
    setAuditNotice(null);
    try {
      const m = await sentinelApi.listMembers();
      setMembers(m);
      try {
        const logs = await sentinelApi.listAuditLogs();
        setAuditLogs(logs);
      } catch (auditErr) {
        if (auditErr instanceof ApiClientError && auditErr.status === 403) {
          setAuditLogs([]);
          setAuditNotice("Audit logs require Admin or Owner role in this organization.");
        } else {
          throw auditErr;
        }
      }
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to load organization settings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSettingsData();
  }, [loadSettingsData]);

  const handleAddMember = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    try {
      const added = await sentinelApi.addMember({ email: inviteEmail, role: inviteRole });
      setInviteEmail("");
      setSuccessMsg(`Added ${added.email} as ${added.role}.`);
      await loadSettingsData();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to add member.");
    }
  };

  const handleCreateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    try {
      const org = await sentinelApi.createOrganization({ name: newOrgName });
      setNewOrgName("");
      await sentinelApi.getMe();
      setSuccessMsg(`Created organization '${org.name}'. Switch organizations in the top bar.`);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to create organization.");
    }
  };

  return (
    <AppShell onOrgChanged={loadSettingsData}>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Organization & RBAC Governance</h1>
          <p className="text-sm text-muted-foreground">
            Manage multi-tenant organizations, 5-tier RBAC roles, and immutable security audit logs.
          </p>
        </div>

        {error ? (
          <div className="flex items-center gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-red-400">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        {successMsg ? (
          <div className="flex items-center gap-2 rounded-md border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-emerald-400">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
        ) : null}

        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Add Organization Member</CardTitle>
              <CardDescription>
                Assign RBAC role (Owner, Admin, Reviewer, Member, Viewer) to a registered user.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleAddMember} className="flex flex-col gap-3 sm:flex-row">
                <Input
                  type="email"
                  required
                  placeholder="teammate@company.com"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                />
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as OrgRole)}
                  className="h-9 rounded-md border border-border bg-background px-3 text-sm"
                >
                  <option value="viewer">Viewer</option>
                  <option value="member">Member</option>
                  <option value="reviewer">Reviewer</option>
                  <option value="admin">Admin</option>
                  <option value="owner">Owner</option>
                </select>
                <Button type="submit">
                  <UserPlus className="h-4 w-4" />
                  Add
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Create Organization</CardTitle>
              <CardDescription>
                Isolate repositories, findings, and audit trails in a dedicated tenant workspace.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleCreateOrg} className="flex gap-3">
                <Input
                  required
                  minLength={2}
                  placeholder="Platform Security Team"
                  value={newOrgName}
                  onChange={(e) => setNewOrgName(e.target.value)}
                />
                <Button type="submit" variant="outline">
                  Create Org
                </Button>
              </form>
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader>
            <CardTitle>Members</CardTitle>
            <CardDescription>{members.length} active members</CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-24 w-full" />
            ) : (
              <div className="divide-y divide-border">
                {members.map((m) => (
                  <div key={m.membership_id} className="py-2.5 flex items-center justify-between text-sm">
                    <div>
                      <p className="font-medium">{m.full_name}</p>
                      <p className="text-xs text-muted-foreground">{m.email}</p>
                    </div>
                    <Badge variant="default">{m.role}</Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Shield className="h-4 w-4 text-primary" />
              Audit Logs
            </CardTitle>
            <CardDescription>
              Immutable record of authentication, RBAC changes, and repository events
            </CardDescription>
          </CardHeader>
          <CardContent>
            {auditNotice ? (
              <p className="text-xs text-muted-foreground">{auditNotice}</p>
            ) : loading ? (
              <Skeleton className="h-28 w-full" />
            ) : auditLogs.length === 0 ? (
              <p className="text-xs text-muted-foreground">No audit events recorded yet.</p>
            ) : (
              <div className="divide-y divide-border">
                {auditLogs.map((log) => (
                  <div key={log.id} className="py-2.5 flex items-center justify-between gap-4 text-xs">
                    <div>
                      <p className="font-mono font-medium">{log.action}</p>
                      <p className="text-muted-foreground">
                        {log.resource_type} · {log.resource_id}
                      </p>
                    </div>
                    <span className="font-mono text-muted-foreground shrink-0">
                      {new Date(log.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
