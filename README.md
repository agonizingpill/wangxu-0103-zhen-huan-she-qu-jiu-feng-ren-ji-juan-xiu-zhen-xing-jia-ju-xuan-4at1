# 针换 · 社区旧缝纫机捐修针型与夹具选择

河岸维修角接收老缝纫机，用社区库存的机针与压脚组成修理包。捐入时的型号贴纸只能作为记录，维修员要实测针槽、伸出和压脚挂距。库存里外观相同的圆柄针可能不配，应隔离的料盒也不能算存货。针换用辨认过的实物接口、可借零件和本地试缝证据作检索，最后按实际盒号和去向交付。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app call recommend-kit --body '{"recommendation":"DESK-R1","machine":"MACHINE-17","query":"cotton narrow hems","textile":"cotton"}'
docker compose up -d --build --wait
curl http://127.0.0.1:18702/health
```

Python 3.11.2，使用标准库，五服务是 API、网关、后台进程、快照及审计。使用 `POST /session` 获取令牌后，按 `GET /commands` 提示提交命令。

| 角色 | 口令 | 工作 |
|---|---|---|
| admin | admin-demo | 登指南与白名单零件、复核料盒和预留维修包 |
| operator | operator-demo | 录机器规格、实机接口、试装针脚及实际交货 |
| viewer | viewer-demo | 查看修理包候选、库存和具体预留凭证 |

1. 08:45 给 `MACHINE-17` 登捐赠单，实测为 flat-130 针型、low-shank 压脚。包装宣传里的近似机型不作判准。
2. 发起 cotton narrow hems 查询。修理词召回、接口余量及实际布况试缝榜做 RRF。圆针或快扣压脚即使词条同样匹配也被排除。
3. 主管复核指南版和测量版。任何已签版变更都使早发候选需要重查。
4. 实机看针柄和压脚编号。值班员按实际装配 `N-FLAT-2/F-LOW-6` 做试缝凭证。
5. 主管预留，真从 `BIN-NA` 和 `BIN-NB` 各取一枚针。吊起隔离时，已预留也不能发放。
6. 核对实取盒及收件台 `DESK-BANK`，逐盒交接。撤销未交接的预留会把明确数量还给原物料盒。

源码见 `domain/`，业务数据库见主 schema 和迁移。其他命令和数据含义见 [维修台的交付口径](docs/workshop-issue.md)。许可证见 [LICENSE](LICENSE)。
