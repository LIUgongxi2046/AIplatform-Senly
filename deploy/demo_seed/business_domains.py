import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text

from .common import DemoSeedContext, count_rows, det_uuid, set_rls

PHARMA_PRODUCTS = [
    ("SKU-100249", "阿莫西林克拉维酸钾分散片", "盒", "LOT-261101", Decimal("24.50")),
    ("SKU-100250", "头孢克肟颗粒", "盒", "LOT-261102", Decimal("28.00")),
    ("SKU-100251", "布洛芬缓释胶囊", "盒", "LOT-261103", Decimal("19.80")),
    ("SKU-100252", "氯雷他定片", "盒", "LOT-261104", Decimal("22.00")),
    ("SKU-100253", "奥美拉唑肠溶胶囊", "盒", "LOT-261105", Decimal("31.50")),
    ("SKU-100254", "蒙脱石散", "盒", "LOT-261106", Decimal("18.00")),
    ("SKU-100255", "连花清瘟胶囊", "盒", "LOT-261107", Decimal("26.80")),
    ("SKU-100256", "苯磺酸氨氯地平片", "盒", "LOT-261108", Decimal("34.00")),
    ("SKU-100257", "二甲双胍缓释片", "盒", "LOT-261109", Decimal("29.50")),
    ("SKU-100258", "阿托伐他汀钙片", "盒", "LOT-261110", Decimal("42.00")),
    ("SKU-100259", "生理盐水鼻腔喷雾器", "支", "LOT-261111", Decimal("36.00")),
    ("SKU-100260", "一次性医用外科口罩", "包", "LOT-261112", Decimal("15.00")),
]

STORES = [
    ("GZ-TH-0248", "广州天河体育西店"),
    ("FS-CC-0032", "佛山禅城祖庙店"),
    ("GZ-YX-0186", "广州越秀中山店"),
    ("SZ-NS-0105", "深圳南山科技园店"),
    ("DG-NH-0088", "东莞南城鸿福路店"),
    ("ZH-XZ-0041", "珠海香洲吉大店"),
]


def _seed_operations(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["operations"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        existing_cases = (
            conn.execute(
                text(
                    "SELECT case_id, case_number, sku, product_name, unit, unit_price "
                    "FROM operations.inventory_exception "
                    "WHERE environment_id = :env AND organization_id = :org ORDER BY case_number"
                ),
                {"env": env, "org": org},
            )
            .mappings()
            .all()
        )
        cases = list(existing_cases)
        needed = max(0, 12 - len(cases))
        for idx in range(needed):
            n = 250 + idx
            cid = str(det_uuid(ctx.organization_id, "demo-ops-case", n))
            cnum = f"INV-{n:04d}"
            sku, pname, unit, batch, price = PHARMA_PRODUCTS[idx % len(PHARMA_PRODUCTS)]
            sid, sname = STORES[idx % len(STORES)]
            etype = ["LOW_STOCK", "EXPIRY_WARNING", "SAFETY_GAP"][idx % 3]
            status = ["Pending", "PendingApproval", "Approved", "Deferred", "Completed"][idx % 5]
            conn.execute(
                text(
                    """
                    INSERT INTO operations.inventory_exception (
                        environment_id, organization_id, case_id, version, created_at, created_by,
                        updated_at, case_number, sku, product_name, store_id, store_name,
                        exception_type, current_stock, safety_stock, unit, batch, daily_sales,
                        unit_price, data_as_of, source, source_version, rule_version,
                        owner_id, owner_name, status, synced_at
                    ) VALUES (
                        :env, :org, :case_id, 1, :now, :actor, :now, :cnum, :sku, :pname,
                        :sid, :sname, :etype, :cur, :safe, :unit, :batch, :daily, :price,
                        :now, 'ERP-WMS', 'WMS-20261208-v1', 'RULE-INV-1.0', :actor,
                        :owner_name, :status, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "case_id": cid,
                    "now": now,
                    "actor": actor,
                    "cnum": cnum,
                    "sku": sku,
                    "pname": pname,
                    "sid": sid,
                    "sname": sname,
                    "etype": etype,
                    "cur": Decimal(8 + idx),
                    "safe": Decimal(40 + idx * 2),
                    "unit": unit,
                    "batch": batch,
                    "daily": Decimal(4 + (idx % 5)),
                    "price": price,
                    "owner_name": ctx.primary_actor_name,
                    "status": status,
                },
            )
            cases.append(
                {
                    "case_id": cid,
                    "case_number": cnum,
                    "sku": sku,
                    "product_name": pname,
                    "unit": unit,
                    "unit_price": price,
                }
            )

        existing_recs = (
            conn.execute(
                text(
                    "SELECT recommendation_id, case_id, revision, quantity, unit "
                    "FROM operations.inventory_recommendation "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .mappings()
            .all()
        )
        recs = list(existing_recs)
        used_cases = {r["case_id"] for r in recs}
        for idx, c in enumerate(cases):
            if len(recs) >= 12:
                break
            if c["case_id"] in used_cases:
                continue
            rid = str(det_uuid(ctx.organization_id, "demo-ops-rec", c["case_id"]))
            qty = Decimal(32 + idx * 4)
            conn.execute(
                text(
                    """
                    INSERT INTO operations.inventory_recommendation (
                        environment_id, organization_id, recommendation_id, version,
                        created_at, created_by, updated_at, case_id, revision, quantity,
                        unit, basis, rule_version, snapshot_version, source_as_of, valid_until,
                        status, modification_reason, confirmed_by, confirmed_name, confirmed_at
                    ) VALUES (
                        :env, :org, :rid, 1, :now, :actor, :now, :cid, 1, :qty, :unit,
                        :basis, 'RULE-INV-1.0', 'SNAP-INV-v1', :now, :valid_until,
                        'Confirmed', '结合门店周转天数与中心仓余量确认补货量', :actor,
                        :owner_name, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rid": rid,
                    "now": now,
                    "actor": actor,
                    "cid": c["case_id"],
                    "qty": qty,
                    "unit": c["unit"],
                    "basis": f"依据门店日均销量与安全库存差额计算建议补货 {qty} {c['unit']}",
                    "valid_until": now + timedelta(days=30),
                    "owner_name": ctx.primary_actor_name,
                },
            )
            recs.append(
                {
                    "recommendation_id": rid,
                    "case_id": c["case_id"],
                    "revision": 1,
                    "quantity": qty,
                    "unit": c["unit"],
                }
            )

        case_price = {c["case_id"]: c["unit_price"] for c in cases}
        existing_apps = count_rows(
            conn, "operations", "approval_application", ctx.environment_id, ctx.organization_id
        )
        for idx, r in enumerate(recs):
            if existing_apps >= 12:
                break
            aid = str(det_uuid(ctx.organization_id, "demo-ops-app", r["recommendation_id"]))
            anum = f"APP-2612-{idx + 10:04d}"
            exists = conn.execute(
                text(
                    "SELECT 1 FROM operations.approval_application "
                    "WHERE environment_id = :env AND organization_id = :org "
                    "AND approval_number = :anum"
                ),
                {"env": env, "org": org, "anum": anum},
            ).scalar_one_or_none()
            if exists:
                continue
            price = Decimal(str(case_price.get(r["case_id"], Decimal("20.00"))))
            qty = Decimal(str(r["quantity"]))
            amt = (price * qty).quantize(Decimal("0.01"))
            st = ["Approved", "Pending", "Approved", "Rejected"][idx % 4]
            dec = "approve" if st == "Approved" else ("reject" if st == "Rejected" else None)
            conn.execute(
                text(
                    """
                    INSERT INTO operations.approval_application (
                        environment_id, organization_id, approval_id, version, created_at,
                        created_by, updated_at, case_id, recommendation_id, recommendation_revision,
                        approval_number, quantity, unit, unit_price, amount, applicant_id,
                        applicant_name, approver_id, approver_name, original_flow, reason,
                        valid_until, parameter_digest, status, decision, decision_reason,
                        decided_at, decided_by, decided_name, authority_ref, external_ref,
                        resource_check, submitted_at, title
                    ) VALUES (
                        :env, :org, :aid, 1, :now, :actor, :now, :cid, :rid, :rev, :anum,
                        :qty, :unit, :price, :amt, :actor, :owner_name, :actor, :owner_name,
                        'ERP 门店补货审批', '补充门店常备与临期周转库存', :valid_until,
                        :pdigest, :status, :dec, :dreason, :decided_at, :decided_by,
                        :decided_name, :auth_ref, :ext_ref,
                        '中心仓可用库存满足门店调拨需求', :now, :title
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "aid": aid,
                    "now": now,
                    "actor": actor,
                    "cid": r["case_id"],
                    "rid": r["recommendation_id"],
                    "rev": r["revision"],
                    "anum": anum,
                    "qty": qty,
                    "unit": r["unit"],
                    "price": price,
                    "amt": amt,
                    "owner_name": ctx.primary_actor_name,
                    "valid_until": now + timedelta(days=90),
                    "pdigest": det_uuid(ctx.organization_id, "ops-digest", aid).hex * 2,
                    "status": st,
                    "dec": dec,
                    "dreason": "已核对数量与预算额度" if dec else None,
                    "decided_at": now if dec else None,
                    "decided_by": actor if dec else None,
                    "decided_name": ctx.primary_actor_name if dec else None,
                    "auth_ref": f"AUTH-2612-{idx + 10:04d}" if dec else None,
                    "ext_ref": f"APVX-{idx + 10:04d}",
                    "title": f"补货审批 {anum}",
                },
            )
            existing_apps += 1

        if (
            count_rows(
                conn, "operations", "metric_definition", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            metric_specs = [
                ("net_sales", "净销售额", "元", "销售金额 - 退款金额"),
                ("gross_margin_rate", "毛利率", "%", "(净销售额 - 销售成本) / 净销售额 * 100"),
                ("order_count", "成交订单数", "单", "有效已结算订单计数"),
                ("avg_ticket", "客单价", "元", "净销售额 / 成交订单数"),
                ("stock_turnover_days", "库存周转天数", "天", "期末库存成本 / 日均销售成本"),
                ("out_of_stock_rate", "缺货率", "%", "缺货 SKU 数 / 在售 SKU 总数 * 100"),
                ("expiry_risk_ratio", "近效期占比", "%", "90天内效期库存金额 / 总库存金额 * 100"),
                (
                    "member_repurchase_rate",
                    "会员复购率",
                    "%",
                    "周期内二次以上消费会员数 / 消费会员总数 * 100",
                ),
                ("rx_prescription_ratio", "处方药销售占比", "%", "处方药销售额 / 净销售额 * 100"),
                ("fulfillment_on_time_rate", "补货准时率", "%", "准时到货补货单 / 总补货单 * 100"),
                ("cold_chain_compliance", "冷链温控达标率", "%", "合格监测记录 / 总监测记录 * 100"),
                (
                    "pharmacist_consult_rate",
                    "药师审方响应率",
                    "%",
                    "按时审核处方数 / 总待审处方数 * 100",
                ),
            ]
            for _idx, (mcode, mname, munit, mformula) in enumerate(metric_specs):
                conn.execute(
                    text(
                        """
                        INSERT INTO operations.metric_definition (
                            environment_id, organization_id, definition_id, version, created_at,
                            created_by, updated_at, metric_code, name, unit, formula,
                            dimensions, metric_version, source, precision, quality_state,
                            mapping_version, missing_reason
                        ) VALUES (
                            :env, :org, :did, 1, :now, :actor, :now, :mcode, :mname, :munit,
                            :mformula, :dims, 'v1.6', 'ERP-POS', 2, 'Verified', 'MAP-v1.2', NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "did": str(det_uuid(ctx.organization_id, "ops-metric-def", mcode)),
                        "now": now,
                        "actor": actor,
                        "mcode": mcode,
                        "mname": mname,
                        "munit": munit,
                        "mformula": mformula,
                        "dims": json.dumps(["organization", "store", "date"], ensure_ascii=False),
                    },
                )

        if (
            count_rows(conn, "operations", "metric_query", ctx.environment_id, ctx.organization_id)
            < 12
        ):
            for idx in range(12):
                qid = str(det_uuid(ctx.organization_id, "ops-metric-query", idx))
                sid, sname = STORES[idx % len(STORES)]
                conn.execute(
                    text(
                        """
                        INSERT INTO operations.metric_query (
                            environment_id, organization_id, query_id, version, created_at,
                            created_by, updated_at, scope_label, store_ids, period_from,
                            period_to, data_as_of, source_version, metric_version,
                            mapping_version, quality_state, missing_reason, conclusion_allowed,
                            metrics, ranking, trend
                        ) VALUES (
                            :env, :org, :qid, 1, :now, :actor, :now, :scope_label, :store_ids,
                            :pfrom, :pto, :now, 'ERP-20261208', 'v1.6', 'MAP-v1.2', 'Verified',
                            NULL, true, :metrics, :ranking, :trend
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "qid": qid,
                        "now": now,
                        "actor": actor,
                        "scope_label": f"{sname}经营指标查询 #{idx + 1:02d}",
                        "store_ids": json.dumps([sid]),
                        "pfrom": date(2026, 12, 1),
                        "pto": date(2026, 12, 8),
                        "metrics": json.dumps(
                            [
                                {
                                    "code": "net_sales",
                                    "label": "净销售额",
                                    "unit": "元",
                                    "precision": 2,
                                    "formula": "销售金额 - 退款金额",
                                    "source": "ERP-POS",
                                    "value": str(82000 + idx * 1850),
                                    "numerator": None,
                                    "denominator": None,
                                    "delta": "+4.2%",
                                    "quality_state": "Verified",
                                }
                            ],
                            ensure_ascii=False,
                        ),
                        "ranking": json.dumps(
                            [
                                {
                                    "store_id": sid,
                                    "store_name": sname,
                                    "value": str(82000 + idx * 1850),
                                    "order_value": str(980 + idx * 35),
                                    "delta": "+4.2%",
                                    "status": "正常",
                                }
                            ],
                            ensure_ascii=False,
                        ),
                        "trend": json.dumps(
                            [
                                {"label": f"12-0{d}", "value": str(78000 + d * 900 + idx * 100)}
                                for d in range(1, 8)
                            ],
                            ensure_ascii=False,
                        ),
                    },
                )

        if (
            count_rows(
                conn, "operations", "analysis_issue", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx in range(12):
                iid = str(det_uuid(ctx.organization_id, "ops-analysis-issue", idx))
                qid = str(det_uuid(ctx.organization_id, "ops-metric-query", idx))
                sid, sname = STORES[idx % len(STORES)]
                st = ["PendingVerification", "InProgress", "Completed", "PendingVerification"][
                    idx % 4
                ]
                conn.execute(
                    text(
                        """
                        INSERT INTO operations.analysis_issue (
                            environment_id, organization_id, issue_id, version, created_at,
                            created_by, updated_at, issue_number, query_id, name, evidence_ref,
                            hypothesis, owner_id, owner_name, due_date, metric_code, metric_version,
                            priority, scope, verification_materials, status
                        ) VALUES (
                            :env, :org, :iid, 1, :now, :actor, :now, :inum, :qid, :name, :eref,
                            :hyp, :actor, :owner_name, :due, 'net_sales', 'v1.6', :prio, :scope,
                            :mats, :status
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "iid": iid,
                        "now": now,
                        "actor": actor,
                        "inum": f"ANL-2612-{idx + 1:04d}",
                        "qid": qid,
                        "name": f"{sname} 慢病复购与毛利波动分析 #{idx + 1:02d}",
                        "eref": f"EVI-ANL-{idx + 1:04d}",
                        "hyp": "部分慢病高周转药品临近安全库存阈值，影响连带成交转化。",
                        "owner_name": ctx.primary_actor_name,
                        "due": date(2026, 12, 20),
                        "prio": ["High", "Medium", "Low"][idx % 3],
                        "scope": sname,
                        "mats": json.dumps(
                            [{"label": "ERP 门店销售台账", "ref": f"ERP-MAT-{idx + 1:04d}"}],
                            ensure_ascii=False,
                        ),
                        "status": st,
                    },
                )


def _seed_fulfillment(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["fulfillment"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        if (
            count_rows(
                conn, "fulfillment", "source_request", ctx.environment_id, ctx.organization_id
            )
            >= 12
        ):
            return
        for idx in range(12):
            sku, pname, unit, _, price = PHARMA_PRODUCTS[idx % len(PHARMA_PRODUCTS)]
            sid, sname = STORES[idx % len(STORES)]
            req_id = str(det_uuid(ctx.organization_id, "demo-fulfill-req", idx))
            doc_id = str(det_uuid(ctx.organization_id, "demo-fulfill-doc", idx))
            ful_id = str(det_uuid(ctx.organization_id, "demo-fulfill-rec", idx))
            evi_id = str(det_uuid(ctx.organization_id, "demo-fulfill-evi", idx))
            req_num = f"SRQ-2612-{idx + 1:04d}"
            doc_num = f"DOC-WMS-{idx + 1:04d}"
            ful_num = f"FUL-2612-{idx + 1:04d}"
            qty = Decimal(40 + idx * 5)
            amt = (qty * price).quantize(Decimal("0.01"))
            req_state = ["Accepted", "Accepted", "Submitted" if False else "Prepared", "Accepted"][
                idx % 4
            ]
            ful_status = ["Shipped", "Received", "PartiallyReceived", "Completed"][idx % 4]
            shipped = qty if ful_status != "PartiallyReceived" else qty
            received = (
                qty
                if ful_status in ("Received", "Completed")
                else (qty - Decimal(6) if ful_status == "PartiallyReceived" else Decimal(0))
            )
            checks = json.dumps(
                [
                    {"name": "原审批有效", "detail": "审批未超期且参数摘要一致", "passed": True},
                    {"name": "业务唯一键检查", "detail": "未发现重复下单记录", "passed": True},
                ],
                ensure_ascii=False,
            )
            pdigest = det_uuid(ctx.organization_id, "fulfill-pdigest", idx).hex * 2
            conn.execute(
                text(
                    """
                    INSERT INTO fulfillment.source_request (
                        environment_id, organization_id, request_id, version, created_at,
                        created_by, updated_at, request_number, case_id, case_number,
                        approval_id, approval_number, approval_parameter_digest,
                        idempotency_key, parameter_digest, sku, product_name, store_id,
                        store_name, quantity, unit, unit_price, amount, approver_id,
                        approver_name, approval_valid_until, approval_decided_at, state,
                        attempt_count, run_ref, submitted_at, last_error_code, last_error_message,
                        source_version, approval_status, current_stock, stock_unit,
                        stock_as_of, checks
                    ) VALUES (
                        :env, :org, :req_id, 1, :now, :actor, :now, :req_num, :cid, :cnum,
                        :aid, :anum, :pdigest, :ikey, :pdigest, :sku, :pname, :sid, :sname,
                        :qty, :unit, :price, :amt, :actor, :owner_name, :valid_until, :now,
                        :state, 1, :run_ref, :now, NULL, NULL, 'WMS-v2.1', 'Approved',
                        :cur_stock, :unit, :now, :checks
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "req_id": req_id,
                    "now": now,
                    "actor": actor,
                    "req_num": req_num,
                    "cid": str(det_uuid(ctx.organization_id, "demo-ops-case", 250 + idx)),
                    "cnum": f"INV-{250 + idx:04d}",
                    "aid": str(det_uuid(ctx.organization_id, "demo-fulfill-app", idx)),
                    "anum": f"APP-2612-{idx + 10:04d}",
                    "pdigest": pdigest,
                    "ikey": f"demo-fulfill-ikey-{idx}",
                    "sku": sku,
                    "pname": pname,
                    "sid": sid,
                    "sname": sname,
                    "qty": qty,
                    "unit": unit,
                    "price": price,
                    "amt": amt,
                    "owner_name": ctx.primary_actor_name,
                    "valid_until": now + timedelta(days=60),
                    "state": req_state,
                    "run_ref": f"RUN-FUL-{idx + 1:04d}",
                    "cur_stock": Decimal(10 + idx),
                    "checks": checks,
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO fulfillment.source_document (
                        environment_id, organization_id, document_id, version, created_at,
                        created_by, updated_at, request_id, document_number, source_system,
                        source_event_id, source_version, state, issued_at, payload
                    ) VALUES (
                        :env, :org, :doc_id, 1, :now, :actor, :now, :req_id, :doc_num, 'WMS',
                        :sevt, '1', :dstate, :now, :payload
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "doc_id": doc_id,
                    "now": now,
                    "actor": actor,
                    "req_id": req_id,
                    "doc_num": doc_num,
                    "sevt": f"WMS-EVT-{idx + 1:04d}",
                    "dstate": "Shipped"
                    if ful_status == "Shipped"
                    else ("Received" if ful_status == "Received" else "Completed"),
                    "payload": json.dumps(
                        {"document_number": doc_num, "quantity": str(qty), "unit": unit},
                        ensure_ascii=False,
                    ),
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO fulfillment.receipt_evidence (
                        environment_id, organization_id, evidence_id, request_id, document_id,
                        source_event_id, request_number, input_summary, output_summary,
                        result_at, checks, passed_count, total_count, integrity_state, evidence_ref
                    ) VALUES (
                        :env, :org, :evi_id, :req_id, :doc_id, :sevt, :req_num, :isum, :osum,
                        :now, :checks, 2, 2, 'COMPLETE', :eref
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "evi_id": evi_id,
                    "req_id": req_id,
                    "doc_id": doc_id,
                    "sevt": f"WMS-EVT-{idx + 1:04d}",
                    "req_num": req_num,
                    "isum": f"{sname} 补货 {pname} {qty}{unit}",
                    "osum": f"源系统建单 {doc_num} 成功并回传单据版本",
                    "now": now,
                    "checks": json.dumps(
                        [
                            {"name": "参数一致性", "passed": True, "detail": "参数摘要匹配原审批"},
                            {
                                "name": "源单回执核对",
                                "passed": True,
                                "detail": f"已取得单据 {doc_num}",
                            },
                        ],
                        ensure_ascii=False,
                    ),
                    "eref": f"EVI-FUL-{idx + 1:04d}",
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO fulfillment.fulfillment_record (
                        environment_id, organization_id, fulfillment_id, version, created_at,
                        created_by, updated_at, fulfillment_number, request_id, document_id,
                        document_number, case_id, case_number, sku, product_name, store_id,
                        store_name, warehouse, unit, ordered_quantity, shipped_quantity,
                        received_quantity, status, quality_state, quality_note, expected_arrival,
                        source_version, source_system, responsible_id, responsible_name,
                        cancel_requested, last_event_at
                    ) VALUES (
                        :env, :org, :ful_id, 1, :now, :actor, :now, :ful_num, :req_id, :doc_id,
                        :doc_num, :cid, :cnum, :sku, :pname, :sid, :sname, '华南中心仓', :unit,
                        :qty, :shipped, :received, :fstatus, 'Qualified', '温湿度及包装完好',
                        :arrival, 1, 'WMS', :actor, :owner_name, false, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "ful_id": ful_id,
                    "now": now,
                    "actor": actor,
                    "ful_num": ful_num,
                    "req_id": req_id,
                    "doc_id": doc_id,
                    "doc_num": doc_num,
                    "cid": str(det_uuid(ctx.organization_id, "demo-ops-case", 250 + idx)),
                    "cnum": f"INV-{250 + idx:04d}",
                    "sku": sku,
                    "pname": pname,
                    "sid": sid,
                    "sname": sname,
                    "unit": unit,
                    "qty": qty,
                    "shipped": shipped,
                    "received": received,
                    "fstatus": ful_status,
                    "arrival": now + timedelta(days=1),
                    "owner_name": ctx.primary_actor_name,
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO fulfillment.fulfillment_event (
                        environment_id, organization_id, event_id, fulfillment_id,
                        source_event_id, source_version, kind, shipped_quantity,
                        received_quantity, occurred_at, detail, applied, ignore_reason, payload
                    ) VALUES (
                        :env, :org, :ev_id, :ful_id, :sevt, 1, 'shipped', :shipped,
                        :received, :now, :detail, true, NULL, :payload
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "ev_id": str(det_uuid(ctx.organization_id, "demo-fulfill-fevt", idx)),
                    "ful_id": ful_id,
                    "sevt": f"FUL-SEVT-{idx + 1:04d}",
                    "shipped": shipped,
                    "received": received,
                    "now": now,
                    "detail": f"华南中心仓已出库 {shipped} {unit}",
                    "payload": json.dumps(
                        {"warehouse": "华南中心仓", "doc_num": doc_num}, ensure_ascii=False
                    ),
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO fulfillment.business_acceptance (
                        environment_id, organization_id, acceptance_id, run_ref, request_id,
                        decision, reason, evidence, confirmed_by, confirmed_name, created_at
                    ) VALUES (
                        :env, :org, :bacc_id, :run_ref, :req_id, 'Accepted',
                        '门店收货及数量验收一致', :evidence, :actor, :owner_name, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "bacc_id": str(det_uuid(ctx.organization_id, "demo-fulfill-bacc", idx)),
                    "run_ref": f"RUN-FUL-{idx + 1:04d}",
                    "req_id": req_id,
                    "evidence": json.dumps([f"EVI-FUL-{idx + 1:04d}"]),
                    "actor": actor,
                    "owner_name": ctx.primary_actor_name,
                    "now": now,
                },
            )
            if idx < 10:
                conn.execute(
                    text(
                        """
                        INSERT INTO fulfillment.difference_record (
                            environment_id, organization_id, difference_id, version, created_at,
                            created_by, updated_at, fulfillment_id, difference_number, kind,
                            quantity, unit, reason, status, responsible_id, responsible_name,
                            resolution, resolved_at, source_flow
                        ) VALUES (
                            :env, :org, :did, 1, :now, :actor, :now, :ful_id, :dnum,
                            :kind, :dqty, :unit, '收货清点存在尾箱数量差异，已登记复核',
                            :dstatus, :actor, :owner_name, :res, :r_at, 'WMS差异单'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "did": str(det_uuid(ctx.organization_id, "demo-fulfill-diff", idx)),
                        "now": now,
                        "actor": actor,
                        "ful_id": ful_id,
                        "dnum": f"DIF-2612-{idx + 1:04d}",
                        "kind": ["Quantity", "Quality"][idx % 2],
                        "dqty": Decimal(2 + (idx % 3)),
                        "unit": unit,
                        "dstatus": ["Pending", "InReview", "Resolved"][idx % 3],
                        "owner_name": ctx.primary_actor_name,
                        "res": "已由中心仓补发并闭环" if idx % 3 == 2 else None,
                        "r_at": now if idx % 3 == 2 else None,
                    },
                )


def _seed_pharmacy(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["pharmacy"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        if (
            count_rows(
                conn, "pharmacy", "pharmacy_material", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx in range(12):
                _, pname, _, _, _ = PHARMA_PRODUCTS[idx % len(PHARMA_PRODUCTS)]
                mid = str(det_uuid(ctx.organization_id, "demo-pharmacy-mat", idx))
                tid = str(det_uuid(ctx.organization_id, "demo-pharmacy-task", idx))
                rid = str(det_uuid(ctx.organization_id, "demo-pharmacy-rev", idx))
                mname = f"{pname} 药事说明书与陈列指引（2026版）"
                conn.execute(
                    text(
                        """
                        INSERT INTO pharmacy.pharmacy_material (
                            environment_id, organization_id, material_id, material_name,
                            material_version, kind, scope, source, document_ref,
                            pharmacist_id, pharmacist_name, version_status, conflict,
                            updated_at, created_at, created_by, extracted_fields
                        ) VALUES (
                            :env, :org, :mid, :mname, '2026-V1', '商品说明书审核资料',
                            '全国门店药事规范', '药监官方说明书库', :dref, :actor,
                            '李药师', '当前有效', '未发现版本冲突', :now, :now, :actor, :fields
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "mid": mid,
                        "mname": mname,
                        "dref": f"DOC-PHM-{idx + 101:04d}",
                        "actor": actor,
                        "now": now,
                        "fields": json.dumps(
                            {
                                "适应症": f"{pname} 常规适用症及剂量说明",
                                "禁忌与警示": "孕妇、哺乳期及严重肝肾功能不全者须遵医嘱",
                                "贮藏条件": "遮光、密封，不超过 25℃ 保存",
                            },
                            ensure_ascii=False,
                        ),
                    },
                )
                tnum = f"PHM-2026-{idx + 10:04d}"
                status = ["待复核", "已完成", "待处理", "待专业复核"][idx % 4]
                conn.execute(
                    text(
                        """
                        INSERT INTO pharmacy.pharmacy_task (
                            environment_id, organization_id, task_id, task_number, subject,
                            purpose, material_id, pharmacist_id, pharmacist_name, status,
                            created_at, updated_at, created_by, case_id
                        ) VALUES (
                            :env, :org, :tid, :tnum, :subj, :purpose, :mid, :actor,
                            '李药师', :status, :now, :now, :actor, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "tid": tid,
                        "tnum": tnum,
                        "subj": f"{pname} 合规核验",
                        "purpose": ctx.purpose,
                        "mid": mid,
                        "actor": actor,
                        "status": status,
                        "now": now,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO pharmacy.pharmacy_review (
                            environment_id, organization_id, review_id, material_id, task_id,
                            conclusion, decision, basis, verified, transfer_position,
                            reviewer_id, reviewer_name, reviewed_at
                        ) VALUES (
                            :env, :org, :rid, :mid, :tid, :conc, :dec,
                            '已核对药监备案版本与包装说明书正文一致', true, NULL,
                            :actor, '陈审核药师', :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": rid,
                        "mid": mid,
                        "tid": tid,
                        "conc": ["资料版本一致", "转交专业岗位", "资料版本一致"][idx % 3],
                        "dec": ["确认当前记录", "暂缓处理", "确认当前记录"][idx % 3],
                        "actor": actor,
                        "now": now,
                    },
                )


def _seed_suppliers(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["suppliers"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    names = [
        "广州医药流通有限公司",
        "深圳九州通药业有限公司",
        "佛山国控大药房配送中心",
        "珠海海王生物供应链公司",
        "东莞康美中药饮片有限公司",
        "中山瑞康医疗器械公司",
        "惠州天士力医药配送中心",
        "江门广药采芝林有限公司",
        "清远同仁堂药业供给中心",
        "肇庆华润医药粤西分公司",
        "汕头康芝药业华南分部",
        "韶关恒瑞医药配送有限公司",
    ]
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        existing = (
            conn.execute(
                text(
                    "SELECT supplier_id FROM suppliers.supplier_profile "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        sids = list(existing)
        mids: list[tuple[str, str]] = []
        existing_mats = conn.execute(
            text(
                "SELECT supplier_id, material_id FROM suppliers.supplier_material "
                "WHERE environment_id = :env AND organization_id = :org"
            ),
            {"env": env, "org": org},
        ).all()
        mids.extend((r[0], r[1]) for r in existing_mats)

        for idx, sname in enumerate(names):
            if len(sids) >= 12 and len(mids) >= 12:
                break
            sid = str(det_uuid(ctx.organization_id, "demo-sup", idx))
            mid = str(det_uuid(ctx.organization_id, "demo-sup-mat", idx))
            anum = f"SUP-003{idx + 10:02d}"
            expiry = "2027-08-31" if idx % 4 != 3 else "2025-11-30"
            conn.execute(
                text(
                    """
                    INSERT INTO suppliers.supplier_profile (
                        environment_id, organization_id, supplier_id, supplier_name,
                        archive_number, material_count, qualification_expiry, status,
                        created_at, updated_at, created_by
                    ) VALUES (
                        :env, :org, :sid, :sname, :anum, :mcnt, :exp, :status,
                        :now, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "sid": sid,
                    "sname": sname,
                    "anum": anum,
                    "mcnt": 6 + (idx % 8),
                    "exp": expiry,
                    "status": "待复核" if idx % 3 == 0 else "已核查",
                    "now": now,
                    "actor": actor,
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO suppliers.supplier_material (
                        environment_id, organization_id, material_id, supplier_id,
                        material_type, material_version, expiry, check_result,
                        source_location, extracted_value, audited_value,
                        created_at, updated_at, created_by
                    ) VALUES (
                        :env, :org, :mid, :sid, :mtype, 'v2.0', :exp, :chk,
                        :sloc, :exp, :exp, :now, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "mid": mid,
                    "sid": sid,
                    "mtype": ["药品经营许可证", "GSP认证证书", "冷链运输资质"][idx % 3],
                    "exp": expiry,
                    "chk": "证件已过期" if expiry.startswith("2025") else "一致",
                    "sloc": f"{sname}-资质档案.pdf 第 {1 + (idx % 3)} 页",
                    "now": now,
                    "actor": actor,
                },
            )
            sids.append(sid)
            mids.append((sid, mid))

        if (
            count_rows(
                conn, "suppliers", "supplier_review", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx, (sid, mid) in enumerate(mids[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO suppliers.supplier_review (
                            environment_id, organization_id, review_id, supplier_id,
                            material_id, decision, basis, reviewer_id, reviewer_name, reviewed_at
                        ) VALUES (
                            :env, :org, :rid, :sid, :mid, :dec,
                            '核对供应商原件扫描页码与有效期一致', :actor, '质量合规主管', :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": str(det_uuid(ctx.organization_id, "demo-sup-rev", idx)),
                        "sid": sid,
                        "mid": mid,
                        "dec": ["确认当前记录", "退回补充材料", "确认当前记录"][idx % 3],
                        "actor": actor,
                        "now": now,
                    },
                )

        if (
            count_rows(
                conn, "suppliers", "supplier_submission", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx, (sid, mid) in enumerate(mids[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO suppliers.supplier_submission (
                            environment_id, organization_id, submission_id, supplier_id,
                            material_id, confirmant_name, conclusion, original_application,
                            request_number, scope, condition, status,
                            created_at, updated_at, created_by
                        ) VALUES (
                            :env, :org, :sub_id, :sid, :mid, '质量合规专员',
                            '准入资料核验完成', 'OA-SUP-202612', :rnum,
                            '华南大区药品与器械采购供货', '按年度GSP复核周期跟踪',
                            :status, :now, :now, :actor
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "sub_id": str(det_uuid(ctx.organization_id, "demo-sup-sub", idx)),
                        "sid": sid,
                        "mid": mid,
                        "rnum": f"SUB-SUP-{idx + 1:04d}",
                        "status": ["待提交", "已提交", "已提交"][idx % 3],
                        "now": now,
                        "actor": actor,
                    },
                )


def _seed_training(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["training"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    courses_spec = [
        ("TRN-OPS-004", "GSP 药品收货与验收规程", "门店药师"),
        ("TRN-OPS-005", "处方药审方与发药核对", "门店药师"),
        ("TRN-OPS-006", "阴凉与冷藏药品温控管理", "门店运营"),
        ("TRN-OPS-007", "近效期药品盘点与下架规范", "门店运营"),
        ("TRN-OPS-008", "医保刷卡与对账异常处理", "门店收银"),
        ("TRN-OPS-009", "慢病会员用药随访沟通技巧", "门店药师"),
        ("TRN-OPS-010", "质量召回门店封存与清点流程", "门店店长"),
        ("TRN-OPS-011", "不良反应监测报告填写规范", "门店药师"),
        ("TRN-OPS-012", "门店突发停电应急处置手册", "门店店长"),
        ("TRN-OPS-013", "新员工岗位安全与隐私保护", "全员通用"),
    ]
    chapters = [
        {"index": 0, "title": "标准操作要点", "content": "明确岗位操作流程、责任边界与核对清单。"},
        {
            "index": 1,
            "title": "异常场景与留痕",
            "content": "出现系统异常或单据不符时的上报与隔离动作。",
        },
    ]
    questions = [
        {
            "index": 0,
            "question": "发现批次异常或温控超限时应先执行什么动作？",
            "options": ["立即隔离并上报质量负责人", "继续正常陈列销售", "自行修改台账", "忽略告警"],
            "answer": "立即隔离并上报质量负责人",
            "basis": "GSP 质量管理规范 · 第五章",
        },
        {
            "index": 1,
            "question": "操作留痕需要核对哪些要素？",
            "options": ["批次号、数量与复核人", "仅记录总金额", "无需记录", "仅口头交接"],
            "answer": "批次号、数量与复核人",
            "basis": "GSP 质量管理规范 · 第六章",
        },
    ]
    pass_rule = {
        "pass_score": 60,
        "retraining_requirement": "未达及格分数需重新完成章节学习后补考。",
    }
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        existing_courses = conn.execute(
            text(
                "SELECT course_id, position FROM training.course "
                "WHERE environment_id = :env AND organization_id = :org"
            ),
            {"env": env, "org": org},
        ).all()
        course_list = [(r[0], r[1]) for r in existing_courses]
        for _idx, (cnum, title, pos) in enumerate(courses_spec):
            if len(course_list) >= 13:
                break
            cid = str(det_uuid(ctx.organization_id, "demo-course", cnum))
            conn.execute(
                text(
                    """
                    INSERT INTO training.course (
                        environment_id, organization_id, course_id, version, created_at,
                        created_by, updated_at, course_number, title, position,
                        chapter_count, chapters, question_bank, pass_rule,
                        syllabus_version, status, published_by, published_at
                    ) VALUES (
                        :env, :org, :cid, 1, :now, :actor, :now, :cnum, :title, :pos,
                        2, :chapters, :qbank, :prule, 'v2.1', 'Published', :actor, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "cid": cid,
                    "now": now,
                    "actor": actor,
                    "cnum": cnum,
                    "title": title,
                    "pos": pos,
                    "chapters": json.dumps(chapters, ensure_ascii=False),
                    "qbank": json.dumps(questions, ensure_ascii=False),
                    "prule": json.dumps(pass_rule, ensure_ascii=False),
                },
            )
            course_list.append((cid, pos))

        principals = list(ctx.preview_principals.values()) or [ctx.primary_actor_id]
        if count_rows(conn, "training", "enrollment", ctx.environment_id, ctx.organization_id) < 12:
            for idx, (cid, pos) in enumerate(course_list[:12]):
                pid = str(principals[idx % len(principals)])
                eid = str(det_uuid(ctx.organization_id, "demo-enroll", cid, pid))
                state = ["Completed", "PendingExam", "Learning", "Completed"][idx % 4]
                prog = 100 if state in ("Completed", "PendingExam") else 50
                conn.execute(
                    text(
                        """
                        INSERT INTO training.enrollment (
                            environment_id, organization_id, enrollment_id, version,
                            created_at, created_by, updated_at, course_id, principal_id,
                            position, progress, state, completed_chapters
                        ) VALUES (
                            :env, :org, :eid, 1, :now, :actor, :now, :cid, :pid, :pos,
                            :prog, :state, :comp
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "eid": eid,
                        "now": now,
                        "actor": actor,
                        "cid": cid,
                        "pid": pid,
                        "pos": pos,
                        "prog": prog,
                        "state": state,
                        "comp": json.dumps([0, 1] if prog == 100 else [0]),
                    },
                )
                att_id = str(det_uuid(ctx.organization_id, "demo-attempt", eid))
                bank = conn.execute(text(
                    "SELECT question_bank FROM training.course WHERE environment_id=:env "
                    "AND organization_id=:org AND course_id=:cid"
                ), {"env": env, "org": org, "cid": cid}).scalar_one()
                answers, basis, score = demo_exam_result(bank, idx % 3 != 2)
                conn.execute(
                    text(
                        """
                        INSERT INTO training.attempt (
                            environment_id, organization_id, attempt_id, version, created_at,
                            created_by, updated_at, attempt_number, enrollment_id, course_id,
                            principal_id, question_bank_version, answers, score, score_state,
                            state, score_basis, retraining_requirement, pass_score, passed,
                            idempotency_key, submitted_at, scored_at
                        ) VALUES (
                            :env, :org, :att_id, 1, :now, :actor, :now, :anum, :eid, :cid,
                            :pid, 'v2.1', :ans, :score, 'Scored', :astate, :basis, :retrain,
                            60, :passed, :ikey, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "att_id": att_id,
                        "now": now,
                        "actor": actor,
                        "anum": f"ATT-2612-{idx + 1:04d}",
                        "eid": eid,
                        "cid": cid,
                        "pid": pid,
                        "ans": json.dumps(answers, ensure_ascii=False),
                        "score": score,
                        "astate": "Scored" if score >= 60 else "Retraining",
                        "basis": json.dumps(basis, ensure_ascii=False),
                        "retrain": None if score >= 60 else "需要重新学习并补考",
                        "passed": "true" if score >= 60 else "false",
                        "ikey": f"demo-attempt-ikey-{idx}",
                    },
                )


def demo_exam_result(bank, pass_exam):
    answers = []
    basis = []
    for index, question in enumerate(bank):
        correct = pass_exam or index != 0
        answer = question["answer"] if correct else next(
            option for option in question["options"] if option != question["answer"]
        )
        answers.append({"question_index": question["index"], "answer": answer})
        basis.append({"question_index": question["index"], "question": question["question"],
                      "your_answer": answer, "correct_answer": question["answer"],
                      "basis": question["basis"], "correct": correct})
    return answers, basis, round(100 * sum(item["correct"] for item in basis) / len(bank))


def _seed_support(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["support"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    topics = [
        "配送温控包装破损咨询",
        "医保电子凭证结算失败核查",
        "处方外配配送时效查询",
        "退货退款到账进度询问",
        "会员积分兑换券未到账",
        "慢病续方复诊提醒咨询",
        "门店自提改同城急送申请",
        "电子发票抬头重开申请",
        "药品说明书剂量核实",
        "冷链药品签收异常补发",
    ]
    facts = {
        "source_version": "OMS-20261208-0930",
        "data_as_of": now.isoformat(),
        "valid_until": (now + timedelta(hours=6)).isoformat(),
        "items": [
            {"label": "最近物流节点", "value": "今天 09:30 到达门店配送站"},
            {"label": "承诺送达窗口", "value": "当日 18:00 前"},
        ],
    }
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        tids = list(
            conn.execute(
                text(
                    "SELECT ticket_id FROM support.ticket "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        for idx, subj in enumerate(topics):
            if len(tids) >= 13:
                break
            tid = str(det_uuid(ctx.organization_id, "demo-ticket", idx))
            tnum = f"CS-1208-{idx + 10:04d}"
            conn.execute(
                text(
                    """
                    INSERT INTO support.ticket (
                        environment_id, organization_id, ticket_id, version, created_at,
                        created_by, updated_at, ticket_number, subject, member_name,
                        assignee_id, assignee_name, order_id, order_number, channel,
                        status, order_facts
                    ) VALUES (
                        :env, :org, :tid, 1, :now, :actor, :now, :tnum, :subj, :member,
                        :actor, '门店客服专员', :oid, :oid, :chan, :status, :facts
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "tid": tid,
                    "now": now,
                    "actor": actor,
                    "tnum": tnum,
                    "subj": subj,
                    "member": f"会员-{idx + 101}",
                    "oid": f"OMS-20261208-{idx + 10:04d}",
                    "chan": ["企业微信", "短信", "小程序客服"][idx % 3],
                    "status": ["Processing", "PendingReply", "Completed", "Pending"][idx % 4],
                    "facts": json.dumps(facts, ensure_ascii=False),
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO support.ticket_event (
                        environment_id, organization_id, event_id, ticket_id, sequence,
                        kind, title, detail, occurred_at, actor_id
                    ) VALUES (
                        :env, :org, :ev_id, :tid, 1, 'ticket.created', '工单创建',
                        :detail, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "ev_id": str(det_uuid(ctx.organization_id, "demo-ticket-evt", idx)),
                    "tid": tid,
                    "detail": f"客服工单 {tnum} 已接入并拉取最新订单事实。",
                    "now": now,
                    "actor": actor,
                },
            )
            tids.append(tid)

        if count_rows(conn, "support", "reply", ctx.environment_id, ctx.organization_id) < 12:
            for idx, tid in enumerate(tids[:12]):
                sent = idx % 2 == 0
                conn.execute(
                    text(
                        """
                        INSERT INTO support.reply (
                            environment_id, organization_id, reply_id, version, created_at,
                            created_by, updated_at, reply_number, ticket_id, content, basis,
                            facts, state, decision, review_reason, channel_request_id, receipt,
                            receipt_state, confirmed_by, confirmed_at, sent_at
                        ) VALUES (
                            :env, :org, :rid, 1, :now, :actor, :now, :rnum, :tid,
                            '您好，已核对订单最新配送节点，预计今日18时前送达。',
                            '依据 OMS 订单实时节点与售后服务 SLA', :facts, :state,
                            :dec, :rreason, :creq, :rcpt, :rstate, :cby, :cat, :sat
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": str(det_uuid(ctx.organization_id, "demo-reply", idx)),
                        "now": now,
                        "actor": actor,
                        "rnum": f"REP-2612-{idx + 1:04d}",
                        "tid": tid,
                        "facts": json.dumps(facts["items"], ensure_ascii=False),
                        "state": "Sent" if sent else "Draft",
                        "dec": "approved" if sent else None,
                        "rreason": "事实核对准确" if sent else None,
                        "creq": f"CH-REQ-{idx + 1:04d}" if sent else None,
                        "rcpt": json.dumps({"delivered": True}, ensure_ascii=False)
                        if sent
                        else None,
                        "rstate": "Received" if sent else "Pending",
                        "cby": actor if sent else None,
                        "cat": now if sent else None,
                        "sat": now if sent else None,
                    },
                )


def _seed_membership(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["membership"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        cids = list(
            conn.execute(
                text(
                    "SELECT campaign_id FROM membership.campaign "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        for idx in range(10):
            if len(cids) >= 13:
                break
            cid = str(det_uuid(ctx.organization_id, "demo-campaign", idx))
            code = f"CMP-2612-{idx + 10:04d}"
            title = [
                "冬季呼吸系统健康关怀",
                "高血压慢病续方提醒",
                "糖尿病季度血糖检测邀约",
                "老年会员冬季防寒贴心提示",
                "婴幼儿营养辅食专题服务",
                "夜间急用药配送通道宣传",
                "会员积分年底清零温馨提示",
                "流感季口罩与防护补给通知",
                "执业药师一对一咨询预约",
                "门店周年义诊与免费血压测量",
            ][idx]
            status = ["Approved", "PendingReview", "Completed", "Draft"][idx % 4]
            conn.execute(
                text(
                    """
                    INSERT INTO membership.campaign (
                        environment_id, organization_id, campaign_id, campaign_code, title,
                        purpose, crm_grant_ref, segment_condition, target_region, channel,
                        unsubscribe_rule, scope_as_of, reachable_count, excluded_count,
                        planned_date, content_version, draft_content, reviewer_name,
                        review_decision, review_basis, approved_content_version, status,
                        version, created_at, updated_at, created_by
                    ) VALUES (
                        :env, :org, :cid, :code, :title, '慢病及会员合规服务通知', :gref,
                        '近90天已授权活跃会员', '华南区域', :chan, '已退订及无授权会员自动排除',
                        :now, :rcnt, 12, '2026-12-15', 'v1', :draft, :rname, :rdec,
                        :rbasis, :acv, :status, 1, :now, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "cid": cid,
                    "code": code,
                    "title": title,
                    "gref": f"CRM-GRANT-{code}",
                    "chan": ["企业微信", "短信"][idx % 2],
                    "now": now,
                    "rcnt": 120 + idx * 15,
                    "draft": f"尊敬的会员，{title}已开启，欢迎前往附近门店咨询执业药师。",
                    "rname": "合规审核专员" if status in ("Approved", "Completed") else None,
                    "rdec": "approve" if status in ("Approved", "Completed") else None,
                    "rbasis": "文案合规且目标人群授权有效"
                    if status in ("Approved", "Completed")
                    else None,
                    "acv": "v1" if status in ("Approved", "Completed") else None,
                    "status": status,
                    "actor": actor,
                },
            )
            cids.append(cid)

        if (
            count_rows(
                conn, "membership", "member_consent", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx in range(6, 16):
                conn.execute(
                    text(
                        """
                        INSERT INTO membership.member_consent (
                            environment_id, organization_id, member_id, member_name, region,
                            active_days, channel_sms, channel_wecom, consent_active,
                            unsubscribed, updated_at
                        ) VALUES (
                            :env, :org, :mid, :mname, '广东', :adays, true, true,
                            :cactive, :unsub, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "mid": f"MEM-{idx:03d}",
                        "mname": f"模拟会员{idx:02d}",
                        "adays": 15 + idx * 3,
                        "cactive": idx % 5 != 0,
                        "unsub": idx % 5 == 0,
                        "now": now,
                    },
                )

        if (
            count_rows(
                conn, "membership", "outreach_request", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx, cid in enumerate(cids[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO membership.outreach_request (
                            environment_id, organization_id, request_id, campaign_id,
                            crm_application_number, content_version, channel, intended_count,
                            sent_count, excluded_count, failed_count, unknown_count, state,
                            recipient_receipts, source_receipt, created_at, updated_at, created_by
                        ) VALUES (
                            :env, :org, :rid, :cid, :capp, 'v1', '企业微信', 100, 96, 4,
                            0, 0, :state, :rrcpt, :srcpt, :now, :now, :actor
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": str(det_uuid(ctx.organization_id, "demo-outreach", idx)),
                        "cid": cid,
                        "capp": f"CRM-APP-{idx + 1:04d}",
                        "state": ["Completed", "Submitted", "Completed"][idx % 3],
                        "rrcpt": json.dumps(
                            [{"member_id": f"MEM-{idx + 1:03d}",
                              "member_name": f"模拟会员{idx + 1:02d}", "status": "delivered"}]
                        ),
                        "srcpt": json.dumps({"batch": f"OUT-{idx + 1:04d}", "ok": True}),
                        "now": now,
                        "actor": actor,
                    },
                )


def _seed_recall(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["recall"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        rids = list(
            conn.execute(
                text(
                    "SELECT recall_id FROM recall.notice "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        for idx in range(10):
            if len(rids) >= 13:
                break
            rid = str(det_uuid(ctx.organization_id, "demo-recall-notice", idx))
            sku, pname, _, batch, _ = PHARMA_PRODUCTS[idx % len(PHARMA_PRODUCTS)]
            status = [
                "PendingScope",
                "ScopeConfirmed",
                "Assigned",
                "PartiallyDisposed",
                "Completed",
            ][idx % 5]
            confirmed = status != "PendingScope"
            conn.execute(
                text(
                    """
                    INSERT INTO recall.notice (
                        environment_id, organization_id, recall_id, recall_number,
                        notice_version, product_name, sku, batch_number, affected_store_count,
                        has_trace_gap, trace_gap_detail, scope_confirmed, scope_confirmed_by,
                        scope_confirmed_at, scope_confirm_basis, status, version,
                        created_at, updated_at, created_by
                    ) VALUES (
                        :env, :org, :rid, :rnum, 'v1.0', :pname, :sku, :batch, 3,
                        false, '已核对中心仓至各门店调拨与零售台账流向一致', :confirmed,
                        :cby, :cat, :cbasis, :status, 1, :now, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rid": rid,
                    "rnum": f"QC-202612-{idx + 10:03d}",
                    "pname": pname,
                    "sku": sku,
                    "batch": batch,
                    "confirmed": confirmed,
                    "cby": actor if confirmed else None,
                    "cat": now if confirmed else None,
                    "cbasis": "已完成批次流向复核" if confirmed else None,
                    "status": status,
                    "now": now,
                    "actor": actor,
                },
            )
            rids.append(rid)

        if count_rows(conn, "recall", "store_task", ctx.environment_id, ctx.organization_id) < 12:
            for idx, rid in enumerate(rids[:12]):
                sid, sname = STORES[idx % len(STORES)]
                conn.execute(
                    text(
                        """
                        INSERT INTO recall.store_task (
                            environment_id, organization_id, task_id, recall_id, store_id,
                            store_name, assignee_id, assignee_name, target_qty, disposed_qty,
                            quarantined_qty, acceptance_status, disposal_status,
                            source_disposal_ref, evidence_note, deadline_at, requirement,
                            case_id, updated_at
                        ) VALUES (
                            :env, :org, :tid, :rid, :sid, :sname, :actor, :aname, 60,
                            :dqty, :qqty, :astatus, :dstatus, :sref, '已封存并登记退仓清点单',
                            '2026-12-20 18:00', '24小时内下架封存同批次商品并上报数量', NULL, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "tid": str(det_uuid(ctx.organization_id, "demo-recall-task", idx)),
                        "rid": rid,
                        "sid": sid,
                        "sname": sname,
                        "actor": actor,
                        "aname": ctx.primary_actor_name,
                        "dqty": 60 if idx % 3 == 0 else 20,
                        "qqty": 60 if idx % 3 != 0 else 0,
                        "astatus": "Accepted" if idx % 2 == 0 else "Pending",
                        "dstatus": "Disposed" if idx % 3 == 0 else "Pending",
                        "sref": f"WMS-RET-{idx + 1:04d}" if idx % 3 == 0 else None,
                        "now": now,
                    },
                )


def _seed_replenishment(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["replenishment"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        if count_rows(conn, "replenishment", "plan", ctx.environment_id, ctx.organization_id) >= 12:
            return
        for idx in range(11):
            sku, pname, unit, _, price = PHARMA_PRODUCTS[idx % len(PHARMA_PRODUCTS)]
            sid, sname = STORES[idx % len(STORES)]
            rec_qty = 40 + idx * 5
            est_cost = (Decimal(rec_qty) * price).quantize(Decimal("0.01"))
            conn.execute(
                text(
                    """
                    INSERT INTO replenishment.plan (
                        environment_id, organization_id, plan_id, plan_code, case_number,
                        sku, product_name, store_id, store_name, unit, unit_price_cny,
                        lead_time_days, daily_sales, current_stock, in_transit_stock,
                        safety_stock, pack_size, min_order_qty, budget_limit_cny,
                        recommended_qty, estimated_cost_cny, constraint_feasible,
                        constraint_message, calculation_basis, stock_snapshot_version,
                        baseline_version, adjustment_reason, status, adopted_approval_id,
                        adopted_fulfillment_id, model_run_id, model_call_id, version,
                        created_at, updated_at, created_by
                    ) VALUES (
                        :env, :org, :pid, :pcode, :cnum, :sku, :pname, :sid, :sname,
                        :unit, :price, 2, :dsales, 12, 0, 36, 10, 10, 5000.00, :rqty,
                        :ecost, true, '满足包装规格、起订量与预算约束',
                        '按安全库存与交期销量确定性公式计算（FR16独立预测服务保持INACTIVE）',
                        1, 'BL-2026Q4-V1', NULL, :status, NULL, NULL, NULL, NULL, 1,
                        :now, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "pid": str(det_uuid(ctx.organization_id, "demo-rpl-plan", idx)),
                    "pcode": f"RPL-2612-{idx + 10:04d}",
                    "cnum": f"INV-{250 + idx:04d}",
                    "sku": sku,
                    "pname": pname,
                    "sid": sid,
                    "sname": sname,
                    "unit": unit,
                    "price": price,
                    "dsales": Decimal(6 + (idx % 5)),
                    "rqty": rec_qty,
                    "ecost": est_cost,
                    "status": ["Calculated", "Confirmed", "Adopted", "Calculated"][idx % 4],
                    "now": now,
                    "actor": actor,
                },
            )


def _seed_followup(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["followup"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        if count_rows(conn, "followup", "task", ctx.environment_id, ctx.organization_id) >= 12:
            return
        subjects = [
            "高血压慢病季度用药随访",
            "2型糖尿病空腹血糖复查随访",
            "高血脂他汀类药物依从性回访",
            "哮喘吸入剂规范使用指导",
            "冠心病抗血小板用药安全回访",
            "痛风降尿酸阶段复诊提醒",
            "甲状腺素片剂量复核回访",
            "骨质疏松补钙周期随访",
            "过敏性鼻炎季节性用药指导",
            "术后抗凝用药监测回访",
        ]
        for idx, subj in enumerate(subjects):
            fid = str(det_uuid(ctx.organization_id, "demo-followup", idx))
            fnum = f"FU-1208-{idx + 10:04d}"
            status = ["PendingReview", "PendingContact", "Completed", "ContactedPendingResult"][
                idx % 4
            ]
            conn.execute(
                text(
                    """
                    INSERT INTO followup.task (
                        environment_id, organization_id, followup_id, followup_number,
                        patient_name, subject, purpose, consent_scope, consent_active,
                        assignee_id, assignee_name, source_doc_ref, facts_summary,
                        pending_checks, draft_version, channel, review_decision, review_basis,
                        reviewed_by, reviewed_at, approved_draft_version, outreach_request_id,
                        channel_receipt_state, service_outcome, case_id, status, version,
                        created_at, updated_at, created_by, model_run_id, model_call_id
                    ) VALUES (
                        :env, :org, :fid, :fnum, :pname, :subj, '慢病用药随访服务',
                        '慢病随访（电话/企业微信，有效授权）', true, :actor, :aname,
                        :sdoc, '已核对历史购药周期与最近一次血压/血糖记录',
                        :pchk, 1, '企业微信', :rdec, :rbasis, :rby, :rat, :adv, NULL,
                        NULL, NULL, NULL, :status, 1, :now, :now, :actor, NULL, NULL
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "fid": fid,
                    "fnum": fnum,
                    "pname": f"随访患者-{idx + 201}",
                    "subj": subj,
                    "actor": actor,
                    "aname": ctx.primary_actor_name,
                    "sdoc": f"CRM-FU-{idx + 1:04d}",
                    "pchk": json.dumps(
                        ["核对最近购药日期", "确认不良反应情况"], ensure_ascii=False
                    ),
                    "rdec": "approve" if status != "PendingReview" else None,
                    "rbasis": "授权有效且事实核查完成" if status != "PendingReview" else None,
                    "rby": actor if status != "PendingReview" else None,
                    "rat": now if status != "PendingReview" else None,
                    "adv": 1 if status != "PendingReview" else None,
                    "status": status,
                    "now": now,
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO followup.event (
                        environment_id, organization_id, event_id, followup_id, sequence,
                        kind, title, detail, occurred_at, actor_id
                    ) VALUES (
                        :env, :org, :ev_id, :fid, 1, 'followup.created', '创建慢病随访任务',
                        :detail, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "ev_id": str(det_uuid(ctx.organization_id, "demo-followup-evt", idx)),
                    "fid": fid,
                    "detail": f"随访任务 {fnum} 已创建。",
                    "now": now,
                    "actor": actor,
                },
            )


def _seed_opportunities(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["opportunities"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    scenes = [
        ("门店近效期库存智能预警", "库存治理", "WMS/ERP"),
        ("执业药师审方辅助核查", "药事合规", "审方系统"),
        ("高毛利慢病联合用药推荐", "门店运营", "POS/CRM"),
        ("供应商GSP资质自动年审", "采购质量", "SRM"),
        ("冷链超温告警与隔离闭环", "质量合规", "IoT温控"),
        ("门店自动补货参数优化", "供应链", "ERP-WMS"),
        ("全渠道客服订单事实速查", "客户服务", "OMS/企微"),
        ("质量召回影响批次溯源", "质量合规", "ERP/WMS"),
        ("门店新员工岗位实操陪练", "人才培训", "LMS"),
        ("会员慢病随访合规外呼", "会员运营", "CRM"),
        ("医保对账异常自动核查", "财务稽核", "HIS/POS"),
        ("区域新品铺货成效跟踪", "商品运营", "BI/POS"),
    ]
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        if (
            count_rows(
                conn, "opportunities", "service_request", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx, (title, domain, sys_name) in enumerate(scenes):
                rid = str(det_uuid(ctx.organization_id, "demo-opp-req", idx))
                rnum = f"REQ-202612-{idx + 10:04d}"
                status = ["Draft", "Evaluating", "Developing", "Delivered"][idx % 4]
                crit = [{"label": "正常与异常样例核对通过", "checked": status == "Delivered"}]
                conn.execute(
                    text(
                        """
                        INSERT INTO opportunities.service_request (
                            environment_id, organization_id, request_id, version, created_at,
                            created_by, updated_at, request_number, title, system, scope,
                            goal, acceptance, due_date, department, owner_id, owner_name,
                            assignee_id, assignee_name, status, attachments, criteria, timeline
                        ) VALUES (
                            :env, :org, :rid, 1, :now, :actor, :now, :rnum, :title, :sys,
                            '华南大区 128 家门店', :goal, '模拟业务流程与审批全部可复核',
                            :due, :dept, :actor, :oname, :actor, :oname, :status, '[]'::jsonb,
                            :crit, '[]'::jsonb
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": rid,
                        "now": now,
                        "actor": actor,
                        "rnum": rnum,
                        "title": f"{title}需求",
                        "sys": sys_name,
                        "goal": f"在{domain}场景实现业务提效与合规可追溯。",
                        "due": date(2026, 12, 31),
                        "dept": domain,
                        "oname": ctx.primary_actor_name,
                        "status": status,
                        "crit": json.dumps(crit, ensure_ascii=False),
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO opportunities.service_request_revision (
                            environment_id, organization_id, request_id, revision, status,
                            goal, acceptance, attachments, criteria, created_at, created_by
                        ) VALUES (
                            :env, :org, :rid, 1, :status, :goal, '模拟业务流程与审批全部可复核',
                            '[]'::jsonb, :crit, :now, :actor
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": rid,
                        "status": status,
                        "goal": f"在{domain}场景实现业务提效与合规可追溯。",
                        "crit": json.dumps(crit, ensure_ascii=False),
                        "now": now,
                        "actor": actor,
                    },
                )

        if (
            count_rows(
                conn, "opportunities", "planning_scene", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx, (title, domain, sys_name) in enumerate(scenes):
                sc_id = str(det_uuid(ctx.organization_id, "demo-opp-scene", idx))
                score = Decimal(72 + (idx % 20))
                crit = [{"condition": "数据来源与审批流程明确", "registered": sys_name,
                         "pending": "核查业务审批记录"}]
                conn.execute(
                    text(
                        """
                        INSERT INTO opportunities.planning_scene (
                            environment_id, organization_id, scene_id, version, created_at,
                            created_by, updated_at, title, domain, owner_id, owner_name,
                            system, scope, objective, status, readiness_ref, readiness_revision,
                            value_record_ref, latest_score, evidence_refs, dependencies,
                            criteria, budget, published_version
                        ) VALUES (
                            :env, :org, :sc_id, 1, :now, :actor, :now, :title, :domain,
                            :actor, :oname, :sys, '华南 128 家直营门店', :obj, :status,
                            NULL, NULL, NULL, :score, '[]'::jsonb, '[]'::jsonb, :crit,
                            :budget, 'v1.0'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "sc_id": sc_id,
                        "now": now,
                        "actor": actor,
                        "title": title,
                        "domain": domain,
                        "oname": ctx.primary_actor_name,
                        "sys": sys_name,
                        "obj": f"面向{domain}场景建设标准智能辅助能力。",
                        "status": ["Reviewing", "Verifying", "Operating"][idx % 3],
                        "score": score,
                        "crit": json.dumps(crit, ensure_ascii=False),
                        "budget": Decimal("50000.00"),
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO opportunities.scene_evidence (
                            environment_id, organization_id, evidence_id, version, created_at,
                            created_by, updated_at, scene_id, title, source, published_on,
                            checked_on, version_label, industry_fact, limits, business_step,
                            locator, state, note
                        ) VALUES (
                            :env, :org, :evi_id, 1, :now, :actor, :now, :sc_id, :etitle,
                            '医药零售行业SOP调研报告', :d1, :d2, 'v1.0',
                            '门店日常复核耗时集中于多系统单据核对。',
                            '仅限已授权门店与脱敏业务数据范围。', '人工复核前预整理',
                            'survey/2026-pharma-ops.pdf#page=4', 'Verified', '已核对原文章节'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "evi_id": str(det_uuid(ctx.organization_id, "demo-scene-evi", idx)),
                        "now": now,
                        "actor": actor,
                        "sc_id": sc_id,
                        "etitle": f"{title}调研证据",
                        "d1": date(2026, 11, 1),
                        "d2": date(2026, 12, 1),
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO opportunities.scene_score (
                            environment_id, organization_id, score_id, version, created_at,
                            created_by, updated_at, scene_id, revision, value_points,
                            data_points, frequency_points, delivery_points, weighted_score,
                            score_state, readiness_ref, value_record_ref, evidence_refs,
                            reason, reviewer_id
                        ) VALUES (
                            :env, :org, :score_id, 1, :now, :actor, :now, :sc_id, 1,
                            24, 22, 16, 15, :score, 'Known', NULL, NULL,
                            :erefs, '综合业务价值与数据准备度评分达标', :actor
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "score_id": str(det_uuid(ctx.organization_id, "demo-scene-score", idx)),
                        "now": now,
                        "actor": actor,
                        "sc_id": sc_id,
                        "score": score,
                        "erefs": json.dumps([f"EVI-SCN-{idx + 1:04d}"]),
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO opportunities.scene_roadmap (
                            environment_id, organization_id, roadmap_id, version, created_at,
                            created_by, updated_at, scene_id, revision, near_term_goal,
                            long_term_goal, priority, dependencies, resources,
                            acceptance_conditions, receiver_id, receiver_name,
                            decision_version, evidence_refs, reason
                        ) VALUES (
                            :env, :org, :rm_id, 1, :now, :actor, :now, :sc_id, 1,
                            '完成SIMULATED全流程联调与10店试点',
                            '覆盖全区直营门店并建立持续指标监测',
                            :prio, :deps, :res, '业务验收全项通过且审批链路无阻塞', :actor,
                            :oname, 'v1.0', :erefs, '结合阶段排期与部门人手确定路线图'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rm_id": str(det_uuid(ctx.organization_id, "demo-scene-rm", idx)),
                        "now": now,
                        "actor": actor,
                        "sc_id": sc_id,
                        "prio": ["P0", "P1", "P2"][idx % 3],
                        "deps": json.dumps([sys_name]),
                        "res": json.dumps(["门店运营", "平台开发"]),
                        "oname": ctx.primary_actor_name,
                        "erefs": json.dumps([f"EVI-RM-{idx + 1:04d}"]),
                    },
                )


def _seed_readiness(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["readiness"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    check_kinds = [
        ("ACCOUNT_ENVIRONMENT", "账号与运行环境"),
        ("DATA_LICENSE", "数据许可与授权范围"),
        ("INTERFACE", "业务接口可用性"),
        ("BUSINESS_BASELINE", "业务基线记录"),
        ("REAL_SAMPLES", "真实任务样本"),
        ("ACCEPTANCE_THRESHOLDS", "专属验收阈值"),
        ("SUPPORT_PERSONNEL", "支持与维护人员"),
        ("BUSINESS_RECEIVER", "业务接收人确认"),
        ("COMMITTED_RESOURCES", "预算与工时投入承诺"),
    ]
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        uc_ids = list(
            conn.execute(
                text(
                    "SELECT use_case_id FROM readiness.use_case "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        for idx in range(11):
            if len(uc_ids) >= 12:
                break
            uc_id = str(det_uuid(ctx.organization_id, "demo-uc", idx))
            rd_id = str(det_uuid(ctx.organization_id, "demo-rd", idx))
            opp_id = str(det_uuid(ctx.organization_id, "demo-opp-req", idx))
            checks = [
                {
                    "kind": k,
                    "kind_label": lbl,
                    "status": "SATISFIED",
                    "reason": f"{lbl}已完成 SIMULATED 环境核验",
                    "owner_id": actor,
                    "checked_at": now.isoformat(),
                    "expires_at": (now + timedelta(days=180)).isoformat(),
                    "evidence_refs": [f"EVI-RD-{idx + 1:02d}-{k.lower()}"],
                }
                for k, lbl in check_kinds
            ]
            uc_status = ["Admitted", "Piloting", "Operating", "PendingVerification"][idx % 4]
            conn.execute(
                text(
                    """
                    INSERT INTO readiness.use_case (
                        environment_id, organization_id, use_case_id, version, created_at,
                        created_by, updated_at, opportunity_id, scene_code, title, owner_id,
                        scope_ref, status, definition, readiness_ref, decision_ref, exit_request_ref
                    ) VALUES (
                        :env, :org, :uc_id, 1, :now, :actor, :now, :opp_id, :scode, :title,
                        :actor, :org, :status, :defn, :rd_id, :dec_ref, NULL
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "uc_id": uc_id,
                    "now": now,
                    "actor": actor,
                    "opp_id": opp_id,
                    "scode": f"SCENE-DEMO-{idx + 10:02d}",
                    "title": f"医药零售业务场景用例 #{idx + 10:02d}",
                    "status": uc_status,
                    "defn": json.dumps(
                        {"five_elements": {}, "trigger": "业务事件触发", "notes": "SIMULATED用例"},
                        ensure_ascii=False,
                    ),
                    "rd_id": rd_id,
                    "dec_ref": str(det_uuid(ctx.organization_id, "demo-rd-dec", idx)),
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO readiness.readiness_record (
                        environment_id, organization_id, readiness_id, version, created_at,
                        created_by, updated_at, use_case_id, revision, owner_id, scope_ref,
                        evidence_ref, checks, decision, decision_ref, effective, valid_until,
                        scope_version_label, reason, exit_request_ref
                    ) VALUES (
                        :env, :org, :rd_id, 1, :now, :actor, :now, :uc_id, 1, :actor, :org,
                        :evi_ref, :checks, :dec, :dec_ref, :eff, :vuntil,
                        '广东 128 家门店 / v1.0', 'SIMULATED 准入核验通过', NULL
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rd_id": rd_id,
                    "now": now,
                    "actor": actor,
                    "uc_id": uc_id,
                    "evi_ref": str(det_uuid(ctx.organization_id, "demo-rd-evi", idx)),
                    "checks": json.dumps(checks, ensure_ascii=False),
                    "dec": "APPROVED" if uc_status != "PendingVerification" else "PENDING_REVIEW",
                    "dec_ref": str(det_uuid(ctx.organization_id, "demo-rd-dec", idx)),
                    "eff": uc_status != "PendingVerification",
                    "vuntil": now + timedelta(days=180),
                },
            )
            uc_ids.append(uc_id)

        if (
            count_rows(
                conn, "readiness", "resource_decision", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx, uc_id in enumerate(uc_ids[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO readiness.resource_decision (
                            environment_id, organization_id, decision_id, use_case_id,
                            affected_use_case_ids, decision_type, allocation_summary,
                            reason, evidence_refs, decided_by, decided_at
                        ) VALUES (
                            :env, :org, :did, :uc_id, :affected, 'APPROVE_QUOTA',
                            :rplan, '已核定门店运营、技术支持与模型预算配额',
                            '[]'::jsonb, :actor, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "did": str(det_uuid(ctx.organization_id, "demo-res-dec", idx)),
                        "uc_id": uc_id,
                        "affected": json.dumps([uc_id]),
                        "rplan": json.dumps(
                            {"ops_hours": 40, "dev_hours": 80, "budget_cny": 12000}
                        ),
                        "actor": actor,
                        "now": now,
                    },
                )


def _seed_acceptance(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["acceptance"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        accs = list(
            conn.execute(
                text(
                    "SELECT acceptance_id FROM acceptance.acceptance "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        for idx in range(11):
            if len(accs) >= 12:
                break
            acc_id = str(det_uuid(ctx.organization_id, "demo-acceptance", idx))
            state = ["Passed", "ReviewPending", "Conditional", "Passed"][idx % 4]
            conn.execute(
                text(
                    """
                    INSERT INTO acceptance.acceptance (
                        environment_id, organization_id, acceptance_id, version, scene_id,
                        scene_title, name, approved_scope, owner_id, owner_name, config_version,
                        fixed_count, target_environment, task_set_source, expected_conditions,
                        review_decision, result_diff, evidence_ref, handling_basis, state,
                        full_scope_received, remaining_conditions, created_at, created_by,
                        updated_at, approved_scope_ref
                    ) VALUES (
                        :env, :org, :acc_id, 1, :scode, :stitle, :name,
                        '华南 128 家门店业务验收样本集', :actor, :oname, 'v1.2', 12,
                        'SIMULATED', 'SIMULATED 固定业务任务样本集（12项）',
                        '源版本核对、权限阻断及异常回滚均须符合预期',
                        :rdec, '12 项样本在 SIMULATED 环境核验完成', :eref,
                        '核对审批与源系统回执后确认', :state, :full_rcv, NULL,
                        :now, :actor, :now, NULL
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "acc_id": acc_id,
                    "scode": f"SCENE-DEMO-{idx + 10:02d}",
                    "stitle": f"医药零售业务场景 #{idx + 10:02d}",
                    "name": f"业务场景 #{idx + 10:02d} 独立业务验收（SIMULATED）",
                    "actor": actor,
                    "oname": ctx.primary_actor_name,
                    "rdec": "通过复核" if state == "Passed" else "待复核",
                    "eref": f"EVI-ACC-{idx + 10:04d}",
                    "state": state,
                    "full_rcv": state == "Passed",
                    "now": now,
                },
            )
            accs.append(acc_id)

        if (
            count_rows(
                conn, "acceptance", "verification_item", ctx.environment_id, ctx.organization_id
            )
            < 14
        ):
            for idx, acc_id in enumerate(accs[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO acceptance.verification_item (
                            environment_id, organization_id, item_id, acceptance_id, version,
                            assertion, requested_result, actual_result_ref, evidence_refs,
                            notes, independence, recorded_by, recorded_at
                        ) VALUES (
                            :env, :org, :iid, :acc_id, 1,
                            '业务输入输出口径与权限边界核验一致', 'Passed', :aref,
                            :erefs, 'SIMULATED 环境独立核验通过', 'Independent', :actor, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "iid": str(det_uuid(ctx.organization_id, "demo-acc-item", idx)),
                        "acc_id": acc_id,
                        "aref": f"SIMULATED-RUN-ACC-{idx + 1:02d}",
                        "erefs": json.dumps([f"EVI-ITEM-{idx + 1:04d}"]),
                        "actor": actor,
                        "now": now,
                    },
                )

        if count_rows(conn, "acceptance", "handover", ctx.environment_id, ctx.organization_id) < 10:
            for idx, acc_id in enumerate(accs[:10]):
                conn.execute(
                    text(
                        """
                        INSERT INTO acceptance.handover (
                            environment_id, organization_id, handover_id, acceptance_id,
                            version, receiver_team, asset_package, independent_operations,
                            support_term, support_ends_at, evidence_ref, handling_basis,
                            state, created_at, created_by, updated_at
                        ) VALUES (
                            :env, :org, :hid, :acc_id, 1, '门店运营接收团队',
                            '工作流包 + 运维SOP + 故障处置手册', '接收团队已具备独立值守与复核能力',
                            'FIXED_TERM', :ends, :eref, '完成交接演练并签收', 'Received',
                            :now, :actor, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "hid": str(det_uuid(ctx.organization_id, "demo-acc-handover", idx)),
                        "acc_id": acc_id,
                        "ends": now + timedelta(days=90),
                        "eref": f"EVI-HO-{idx + 1:04d}",
                        "now": now,
                        "actor": actor,
                    },
                )


def _seed_adoption(ctx: DemoSeedContext, now: datetime) -> None:
    engine = ctx.engines["adoption"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    with engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        cohorts = list(
            conn.execute(
                text(
                    "SELECT cohort_id FROM adoption.adoption_cohort "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        for idx in range(11):
            if len(cohorts) >= 12:
                break
            cid = str(det_uuid(ctx.organization_id, "demo-cohort", idx))
            uc_id = str(det_uuid(ctx.organization_id, "demo-uc", idx))
            conn.execute(
                text(
                    """
                    INSERT INTO adoption.adoption_cohort (
                        environment_id, organization_id, cohort_id, version, created_at,
                        created_by, updated_at, name, scope_ref, use_case_id, start_at,
                        end_at, task_set_snapshot_ref, eligibility_rule_version,
                        baseline_ref, comparison_ref, measurement_policy_ref,
                        verification_ref, business_confirmation_ref
                    ) VALUES (
                        :env, :org, :cid, 1, :now, :actor, :now, :name, :org, :uc_id,
                        :s_at, :e_at, :snap, :elig, :base, NULL, :mpol, NULL, NULL
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "cid": cid,
                    "now": now,
                    "actor": actor,
                    "name": f"华南试点门店观察队列 #{idx + 10:02d}（SIMULATED）",
                    "uc_id": uc_id,
                    "s_at": now - timedelta(days=14),
                    "e_at": now + timedelta(days=14),
                    "snap": str(det_uuid(ctx.organization_id, "demo-cohort-snap", idx)),
                    "elig": str(det_uuid(ctx.organization_id, "demo-cohort-elig", idx)),
                    "base": str(det_uuid(ctx.organization_id, "demo-cohort-base", idx)),
                    "mpol": str(det_uuid(ctx.organization_id, "demo-cohort-mpol", idx)),
                },
            )
            cohorts.append(cid)

        if (
            count_rows(conn, "adoption", "adoption_task", ctx.environment_id, ctx.organization_id)
            < 12
        ):
            for idx, cid in enumerate(cohorts[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO adoption.adoption_task (
                            environment_id, organization_id, record_id, task_cohort_id,
                            recorded_by, recorded_at, business_key, source_task_ref,
                            run_id, eligible, entered_ai, adoption, business_complete,
                            quality_accepted, reason, evidence_refs, occurred_at,
                            supersedes_record_id
                        ) VALUES (
                            :env, :org, :rid, :cid, :actor, :now, :bkey, :sref, NULL,
                            true, true, :adopt, true, true,
                            '门店主管在 SIMULATED 环境采纳建议并完成复核闭环',
                            :erefs, :now, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": str(det_uuid(ctx.organization_id, "demo-adopt-task", idx)),
                        "cid": cid,
                        "actor": actor,
                        "now": now,
                        "bkey": f"ADOPT-DEMO-{idx + 10:04d}",
                        "sref": f"ERP-TASK-2612-{idx + 10:04d}",
                        "adopt": ["ORIGINAL", "EDITED", "ORIGINAL"][idx % 3],
                        "erefs": json.dumps([f"EVI-ADOPT-{idx + 10:04d}"]),
                    },
                )

        if (
            count_rows(conn, "adoption", "value_record", ctx.environment_id, ctx.organization_id)
            < 12
        ):
            for idx, cid in enumerate(cohorts[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO adoption.value_record (
                            environment_id, organization_id, value_record_id, version,
                            created_at, created_by, updated_at, task_cohort_id, scope_ref,
                            start_at, end_at, measurement_policy_ref, baseline_ref,
                            comparison_ref, full_time_ref, cost_ref, cash_benefit_ref,
                            released_hours_ref, working_capital_ref, incremental_revenue_ref,
                            profit_contribution_ref, allocation_policy_ref, attribution_limits,
                            measurement_kind, assumptions_ref, calculation_state,
                            calculation_result_ref, verification_ref, finance_decision_ref,
                            confirmed_by, confirmed_at, evidence_refs
                        ) VALUES (
                            :env, :org, :vrid, 1, :now, :actor, :now, :cid, :org,
                            :s_at, :e_at, :mpol, :base, NULL, NULL, NULL, NULL, NULL,
                            NULL, NULL, NULL, :apol,
                            '仅记录 SIMULATED 观察窗口对照结果，未发生真实财务入账核算',
                            'ESTIMATE', NULL, 'INSUFFICIENT_EVIDENCE', NULL, NULL, NULL,
                            NULL, NULL, '[]'::jsonb
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "vrid": str(det_uuid(ctx.organization_id, "demo-val-rec", idx)),
                        "now": now,
                        "actor": actor,
                        "cid": cid,
                        "s_at": now - timedelta(days=14),
                        "e_at": now + timedelta(days=14),
                        "mpol": str(det_uuid(ctx.organization_id, "demo-cohort-mpol", idx)),
                        "base": str(det_uuid(ctx.organization_id, "demo-cohort-base", idx)),
                        "apol": str(det_uuid(ctx.organization_id, "demo-cohort-apol", idx)),
                    },
                )

        if (
            count_rows(conn, "adoption", "support_item", ctx.environment_id, ctx.organization_id)
            < 12
        ):
            for idx, cid in enumerate(cohorts[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO adoption.support_item (
                            environment_id, organization_id, support_item_id, version,
                            created_at, created_by, updated_at, category, description,
                            scope_ref, run_id, device_id, task_cohort_id,
                            evidence_permission_ref, contact_ref, requester_id, owner_id,
                            state, resolution_ref, asset_version_ref, support_effort_ref,
                            notification_ref, verification_ref, confirmation_ref, confirmed_by
                        ) VALUES (
                            :env, :org, :sid, 1, :now, :actor, :now, :cat, :desc, :org,
                            NULL, NULL, :cid, NULL, :actor, :actor,
                            :actor, :state, NULL, NULL, NULL, NULL, NULL, NULL, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "sid": str(det_uuid(ctx.organization_id, "demo-sup-item", idx)),
                        "now": now,
                        "actor": actor,
                        "cat": ["RULE", "INTERFACE", "PERMISSION"][idx % 3],
                        "desc": f"门店试点期支持事项 #{idx + 1:02d}：跟踪字段口径核对结果。",
                        "cid": cid,
                        "state": ["Open", "Assigned", "Resolved"][idx % 3],
                    },
                )

        if (
            count_rows(
                conn, "adoption", "expansion_review", ctx.environment_id, ctx.organization_id
            )
            < 10
        ):
            for idx in range(10):
                conn.execute(
                    text(
                        """
                        INSERT INTO adoption.expansion_review (
                            environment_id, organization_id, expansion_review_id, version,
                            created_at, created_by, updated_at, scene_id, new_scope,
                            differences, tests_and_receivers, budget, evidence_refs,
                            reason, decision, confirmed
                        ) VALUES (
                            :env, :org, :erid, 1, :now, :actor, :now, :scode,
                            :nscope, '新增粤西区域 32 家门店冷链与医保对账差异',
                            '已完成模拟集核验与区域主管签收', '35000.00', :erefs,
                            '试点队列采用率稳定达标，符合扩面前置条件', :dec, :conf
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "erid": str(det_uuid(ctx.organization_id, "demo-exp-rev", idx)),
                        "now": now,
                        "actor": actor,
                        "scode": str(det_uuid(ctx.organization_id, "demo-opp-scene", idx)),
                        "nscope": f"扩展门店分组 #{idx + 1:02d}",
                        "erefs": json.dumps([f"EVI-EXP-{idx + 1:04d}"]),
                        "dec": ["APPROVE_AFTER_VERIFICATION", "NEED_EVIDENCE"][idx % 2],
                        "conf": idx % 2 == 0,
                    },
                )


def seed_business_domains(ctx: DemoSeedContext) -> None:
    now = datetime.now(UTC)
    _seed_operations(ctx, now)
    _seed_fulfillment(ctx, now)
    _seed_pharmacy(ctx, now)
    _seed_suppliers(ctx, now)
    _seed_training(ctx, now)
    _seed_support(ctx, now)
    _seed_membership(ctx, now)
    _seed_recall(ctx, now)
    _seed_replenishment(ctx, now)
    _seed_followup(ctx, now)
    _seed_opportunities(ctx, now)
    _seed_readiness(ctx, now)
    _seed_acceptance(ctx, now)
    _seed_adoption(ctx, now)
