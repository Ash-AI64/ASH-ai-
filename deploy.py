#!/usr/bin/env python3
"""
Railway 自动部署脚本
使用 Railway GraphQL API 完成全部操作：创建项目 → 部署 → 设置环境变量
"""

import json
import os
import httpx

API_URL = "https://backboard.railway.app/graphql/v2"
RAILWAY_TOKEN = "4c1d5ed7-9f9a-4912-978a-9eb9234b70ea"
GITHUB_REPO = "Ash-AI64/ASH-ai-"

# 环境变量
ENV_VARS = {
    "FEISHU_APP_ID": "cli_aaabe270acf8dbc3",
    "FEISHU_APP_SECRET": "MJU038ljhtOpa5MN8edyXfjoM5yRqUsC",
    "ANTHROPIC_API_KEY": "sk-9e90a27a16194ae48900cb59cd332c1c",
}

HEADERS = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {RAILWAY_TOKEN}",
}


def graphql(query, variables=None):
    """执行 GraphQL 请求"""
    body = {"query": query}
    if variables:
        body["variables"] = variables
    resp = httpx.post(API_URL, json=body, headers=HEADERS, timeout=30)
    data = resp.json()
    if "errors" in data:
        raise Exception(f"API Error: {data['errors']}")
    return data["data"]


def main():
    print("=" * 50)
    print("  Railway 自动部署")
    print("=" * 50)

    # 1. 获取当前用户信息
    print("\n[1] 获取账户信息...")
    result = graphql("""
        query {
            me {
                id
                name
                email
            }
        }
    """)
    me = result["me"]
    print(f"    账户: {me['name']} ({me['email']})")
    # Railway 个人账户的 workspaceId 通常和 me.id 相同
    workspace_id = me["id"]
    print(f"    Workspace ID: {workspace_id}")

    # 2. 查询现有项目
    print("\n[2] 查询现有项目...")
    result = graphql("""
        query ($workspaceId: String) {
            projects(workspaceId: $workspaceId) {
                edges {
                    node {
                        id
                        name
                    }
                }
            }
        }
    """, {"workspaceId": workspace_id})

    projects = result["projects"]["edges"]
    print(f"    找到 {len(projects)} 个项目")
    for p in projects:
        print(f"    - {p['node']['name']} (id={p['node']['id'][:20]}...)")

    # 3. 找到或创建 ASH-ai- 项目
    project_id = None
    for p in projects:
        if p["node"]["name"] == "ASH-ai-":
            project_id = p["node"]["id"]
            break

    if project_id:
        print(f"\n[3] 项目已存在: {project_id}")
    else:
        print(f"\n[3] 创建新项目 (workspace: {workspace_id})...")
        result = graphql("""
            mutation ($input: ProjectCreateInput!) {
                projectCreate(input: $input) {
                    id
                    name
                }
            }
        """, {"input": {"name": "ASH-ai-", "workspaceId": workspace_id}})
        project_id = result["projectCreate"]["id"]
        print(f"    创建成功: {project_id}")

    # 4. 删除旧服务（如果有），重新创建
    print("\n[4] 配置服务...")
    result = graphql("""
        query ($projectId: String!) {
            project(id: $projectId) {
                services {
                    edges {
                        node {
                            id
                            name
                        }
                    }
                }
            }
        }
    """, {"projectId": project_id})

    services = []
    try:
        services = result["project"]["services"]["edges"]
    except:
        pass

    if services:
        print(f"    删除 {len(services)} 个旧服务...")
        for s in services:
            sid = s["node"]["id"]
            graphql("""
                mutation ($id: String!) {
                    serviceDelete(id: $id)
                }
            """, {"id": sid})
        print("    已清理旧服务")

    # 5. 从 GitHub 部署
    print("\n[5] 从 GitHub 部署...")
    try:
        result = graphql("""
            mutation ($input: GitHubRepoCreateInput!) {
                githubRepoCreate(input: $input) {
                    id
                    name
                }
            }
        """, {
            "input": {
                "projectId": project_id,
                "repo": GITHUB_REPO,
                "branch": "main",
            }
        })
        service_id = result["githubRepoCreate"]["id"]
        print(f"    服务创建成功: {service_id}")
    except Exception as e:
        print(f"    错误: {e}")
        # 可能已经连接了，查找服务
        result = graphql("""
            query ($projectId: String!) {
                project(id: $projectId) {
                    services {
                        edges {
                            node { id name }
                        }
                    }
                }
            }
        """, {"projectId": project_id})
        services = result["project"]["services"]["edges"]
        if services:
            service_id = services[0]["node"]["id"]
            print(f"    使用已有服务: {service_id}")
        else:
            print("    无法创建或找到服务，请手动在 Railway 网页操作")
            print("    https://railway.app/project/" + project_id)
            return

    # 6. 设置环境变量
    print("\n[6] 设置环境变量...")
    for key, value in ENV_VARS.items():
        try:
            graphql("""
                mutation ($input: VariableUpsertInput!) {
                    variableUpsert(input: $input)
                }
            """, {
                "input": {
                    "projectId": project_id,
                    "environmentId": "production",
                    "pluginId": service_id,
                    "name": key,
                    "value": value,
                }
            })
            print(f"    {key} = ***")
        except Exception as e:
            print(f"    {key} 设置失败: {e}")

    # 7. 触发重新部署
    print("\n[7] 触发部署...")
    try:
        graphql("""
            mutation ($id: String!) {
                serviceDeploy(id: $id)
            }
        """, {"id": service_id})
        print("    部署已触发！")
    except Exception as e:
        print(f"    部署触发失败: {e} (服务可能自动部署)")

    print("\n" + "=" * 50)
    print("  部署完成!")
    print(f"  项目地址: https://railway.app/project/{project_id}")
    print("=" * 50)


if __name__ == "__main__":
    main()
