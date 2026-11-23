import os
import uuid

import psycopg
import pytest


def test_acceptance_reference_scope() -> None:
    environment = str(uuid.uuid4())
    organization = str(uuid.uuid4())
    acceptance = str(uuid.uuid4())
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO acceptance.acceptance "
                "(environment_id,organization_id,acceptance_id,scene_id,scene_title,name,"
                "approved_scope,owner_id,owner_name,config_version,fixed_count,target_environment,"
                "task_set_source,expected_conditions,created_at,created_by,updated_at) "
                "VALUES (%s,%s,%s,'scene','scene','name','scope','owner','owner','v1',"
                "1,'test','source','conditions',now(),'owner',now())",
                (environment, organization, acceptance),
            )
            statement = (
                "INSERT INTO acceptance.verification_item "
                "(environment_id,organization_id,item_id,acceptance_id,assertion,"
                "requested_result,evidence_refs,recorded_by,recorded_at) "
                "VALUES (%s,%s,%s,%s,'assertion','NOT_RUN','[]','owner',now())"
            )
            cursor.execute(statement, (environment, organization, str(uuid.uuid4()), acceptance))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                cursor.execute(
                    "INSERT INTO acceptance.handover "
                    "(environment_id,organization_id,handover_id,acceptance_id,receiver_team,"
                    "asset_package,independent_operations,support_term,evidence_ref,handling_basis,"
                    "created_at,created_by,updated_at) "
                    "VALUES (%s,%s,%s,%s,'team','assets','operations','ONGOING',"
                    "'evidence','basis',now(),'owner',now())",
                    (environment, organization, str(uuid.uuid4()), acceptance),
                )
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (environment, str(uuid.uuid4()), str(uuid.uuid4()), acceptance)
                )
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (str(uuid.uuid4()), organization, str(uuid.uuid4()), acceptance)
                )
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            handover = (
                "INSERT INTO acceptance.handover "
                "(environment_id,organization_id,handover_id,acceptance_id,receiver_team,"
                "asset_package,independent_operations,support_term,evidence_ref,handling_basis,"
                "created_at,created_by,updated_at) "
                "VALUES (%s,%s,%s,%s,'team','assets','operations','ONGOING',"
                "'evidence','basis',now(),'owner',now())"
            )
            cursor.execute(handover, (environment, organization, str(uuid.uuid4()), acceptance))
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    handover, (environment, str(uuid.uuid4()), str(uuid.uuid4()), acceptance)
                )
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    handover, (str(uuid.uuid4()), organization, str(uuid.uuid4()), acceptance)
                )
        connection.rollback()


def test_data_references_scope() -> None:
    environment, organization, source, batch = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO data.source_connection "
                "(environment_id,organization_id,source_id,name,kind,system,owner_name,scope,"
                "frequency,watermark_field,key_fields,license,api_id,credential_ref,schema_version,"
                "status,created_at,updated_at) VALUES (%s,%s,%s,'source','REST_API','system',"
                "'owner','scope','daily','updated','[]','license','api','credential','v1',"
                "'NORMAL',now(),now())", (environment, organization, source),
            )
            batch_sql = (
                "INSERT INTO data.sync_batch "
                "(environment_id,organization_id,batch_id,source_id,mode,read_count,accepted_count,"
                "quarantined_count,deduplicated_count,status,started_at,finished_at,watermark,"
                "reason,counts_reconciled) VALUES (%s,%s,%s,%s,'FULL',0,0,0,0,'SUCCEEDED',"
                "now(),now(),'watermark','reason',true)"
            )
            evidence_sql = (
                "INSERT INTO data.sync_evidence "
                "(environment_id,organization_id,evidence_id,batch_id,ordinal,rule,target,"
                "expected,handling,state) VALUES (%s,%s,%s,%s,1,'rule','target','expected',"
                "'handling','PASSED')"
            )
            rejection_sql = (
                "INSERT INTO data.sync_rejection "
                "(environment_id,organization_id,rejection_id,batch_id,ordinal,subject,field,"
                "handling,state) VALUES (%s,%s,%s,%s,1,'subject','field','handling','REJECTED')"
            )
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute(batch_sql, (environment, organization, batch, source))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                cursor.execute(evidence_sql, (environment, organization, str(uuid.uuid4()), batch))
                cursor.execute(rejection_sql, (environment, organization, str(uuid.uuid4()), batch))
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            for statement, parent in (
                (batch_sql, source), (evidence_sql, batch), (rejection_sql, batch)
            ):
                if statement != batch_sql:
                    cursor.execute(
                        statement, (environment, organization, str(uuid.uuid4()), parent)
                    )
                cursor.execute("SAVEPOINT foreign_scope")
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(
                        statement, (environment, str(uuid.uuid4()), str(uuid.uuid4()), parent)
                    )
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(
                        statement, (str(uuid.uuid4()), organization, str(uuid.uuid4()), parent)
                    )
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            cursor.execute("SET CONSTRAINTS ALL DEFERRED")
            deferred_batch = str(uuid.uuid4())
            cursor.execute(
                evidence_sql, (environment, organization, str(uuid.uuid4()), deferred_batch)
            )
            cursor.execute(
                rejection_sql, (environment, organization, str(uuid.uuid4()), deferred_batch)
            )
            cursor.execute(batch_sql, (environment, organization, deferred_batch, source))
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        connection.rollback()


def test_adoption_reference_scope() -> None:
    environment, organization, cohort = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO adoption.adoption_cohort "
                "(environment_id,organization_id,cohort_id,created_at,created_by,updated_at,"
                "name,scope_ref,start_at,end_at,task_set_snapshot_ref,eligibility_rule_version,"
                "measurement_policy_ref) VALUES (%s,%s,%s,now(),'owner',now(),'cohort','scope',"
                "now(),now(),'snapshot','v1','policy')", (environment, organization, cohort),
            )
            statement = (
                "INSERT INTO adoption.value_record "
                "(environment_id,organization_id,value_record_id,created_at,created_by,updated_at,"
                "task_cohort_id,scope_ref,start_at,end_at,measurement_policy_ref,"
                "allocation_policy_ref,attribution_limits,measurement_kind,calculation_state,"
                "evidence_refs) VALUES (%s,%s,%s,now(),'owner',now(),%s,'scope',now(),now(),"
                "'policy','allocation','limits','baseline','pending','[]')"
            )
            cursor.execute(statement, (environment, organization, str(uuid.uuid4()), cohort))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (environment, str(uuid.uuid4()), str(uuid.uuid4()), cohort)
                )
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (str(uuid.uuid4()), organization, str(uuid.uuid4()), cohort)
                )
        connection.rollback()


@pytest.mark.parametrize("table,id_column,extra_columns,extra_values", [
    ("scene_evidence", "evidence_id",
     "title,source,version_label,industry_fact,limits,business_step,locator,state,note",
     "'title','source','v1','fact','limits','step','locator','active','note'"),
    ("scene_score", "score_id", "revision,score_state,evidence_refs,reason,reviewer_id",
     "1,'ready','[]','reason','owner'"),
    ("scene_review", "review_id", "decision,scope,evidence_refs,reason",
     "'approve','scope','[]','reason'"),
    ("scene_roadmap", "roadmap_id", "revision,near_term_goal,long_term_goal,priority,dependencies,"
     "resources,acceptance_conditions,receiver_id,receiver_name,decision_version,evidence_refs,"
     "reason",
     "1,'near','long','normal','[]','[]','accept','owner','owner','v1','[]','reason'"),
    ("scene_exit", "exit_id", "status,scope,open_items,receiver_id,receiver_name,effective_at,"
     "evidence_refs,reason,handoff_refs", "'ready','scope','items','owner','owner',now(),'[]',"
     "'reason','[]'"),
])
def test_opportunity_scene_reference_scope(
    table: str, id_column: str, extra_columns: str, extra_values: str
) -> None:
    environment, organization, scene = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO opportunities.planning_scene "
                "(environment_id,organization_id,scene_id,created_at,created_by,updated_at,title,"
                "domain,owner_id,owner_name,system,scope,objective,status,evidence_refs,dependencies,"
                "criteria,published_version) VALUES (%s,%s,%s,now(),'owner',now(),'title',"
                "'domain','owner','owner','system','scope','goal','draft','[]','[]','[]','v1')",
                (environment, organization, scene),
            )
            statement = (
                f"INSERT INTO opportunities.{table} "
                f"(environment_id,organization_id,{id_column},scene_id,created_at,created_by,"
                f"updated_at,{extra_columns}) VALUES (%s,%s,%s,%s,now(),'owner',now(),"
                f"{extra_values})"
            )
            cursor.execute(statement, (environment, organization, str(uuid.uuid4()), scene))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (environment, str(uuid.uuid4()), str(uuid.uuid4()), scene)
                )
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (str(uuid.uuid4()), organization, str(uuid.uuid4()), scene)
                )
        connection.rollback()


def test_opportunity_request_reference_scope() -> None:
    environment, organization, request = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO opportunities.service_request "
                "(environment_id,organization_id,request_id,created_at,created_by,updated_at,"
                "request_number,title,system,scope,goal,acceptance,due_date,department,owner_id,"
                "owner_name,status,attachments,criteria,timeline) VALUES "
                "(%s,%s,%s,now(),'owner',now(),'number','title','system','scope','goal',"
                "'acceptance',current_date,'department','owner','owner','draft','[]','[]','[]')",
                (environment, organization, request),
            )
            statement = (
                "INSERT INTO opportunities.service_request_revision "
                "(environment_id,organization_id,request_id,revision,status,goal,acceptance,"
                "attachments,criteria,created_at,created_by) VALUES "
                "(%s,%s,%s,1,'draft','goal','acceptance','[]','[]',now(),'owner')"
            )
            cursor.execute(statement, (environment, organization, request))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(statement, (environment, str(uuid.uuid4()), request))
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(statement, (str(uuid.uuid4()), organization, request))
        connection.rollback()


@pytest.mark.parametrize("table", ["supplier_review", "supplier_submission"])
def test_supplier_reference_scope(table: str) -> None:
    environment, organization, supplier, material = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO suppliers.supplier_profile "
                "(environment_id,organization_id,supplier_id,supplier_name,archive_number,"
                "material_count,qualification_expiry,created_at,updated_at,created_by) "
                "VALUES (%s,%s,%s,'supplier','archive',1,'2027',now(),now(),'owner')",
                (environment, organization, supplier),
            )
            material_sql = (
                "INSERT INTO suppliers.supplier_material "
                "(environment_id,organization_id,material_id,supplier_id,material_type,"
                "material_version,expiry,check_result,source_location,extracted_value,audited_value,"
                "created_at,updated_at,created_by) VALUES (%s,%s,%s,%s,'type','v1','2027',"
                "'check','source','value','value',now(),now(),'owner')"
            )
            cursor.execute(material_sql, (environment, organization, material, supplier))
            if table == "supplier_review":
                statement = (
                    "INSERT INTO suppliers.supplier_review "
                    "(environment_id,organization_id,review_id,supplier_id,material_id,decision,"
                    "basis,reviewer_id,reviewer_name,reviewed_at) "
                    "VALUES (%s,%s,%s,%s,%s,'确认当前记录','basis','owner','owner',now())"
                )
            else:
                statement = (
                    "INSERT INTO suppliers.supplier_submission "
                    "(environment_id,organization_id,submission_id,supplier_id,material_id,"
                    "confirmant_name,conclusion,original_application,request_number,scope,"
                    "condition,created_at,updated_at,created_by) VALUES "
                    "(%s,%s,%s,%s,%s,'owner','conclusion','source','number','scope',"
                    "'condition',now(),now(),'owner')"
                )
            cursor.execute(
                statement, (environment, organization, str(uuid.uuid4()), supplier, material)
            )
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            for values in (
                (environment, str(uuid.uuid4()), str(uuid.uuid4()), supplier, material),
                (str(uuid.uuid4()), organization, str(uuid.uuid4()), supplier, material),
                (environment, organization, str(uuid.uuid4()), str(uuid.uuid4()), material),
            ):
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(statement, values)
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    material_sql, (environment, str(uuid.uuid4()), str(uuid.uuid4()), supplier)
                )
        connection.rollback()


def test_pharmacy_reference_scope() -> None:
    environment, organization, material, task = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO pharmacy.pharmacy_material "
                "(environment_id,organization_id,material_id,material_name,material_version,kind,"
                "scope,source,document_ref,pharmacist_id,pharmacist_name,updated_at,created_at,"
                "created_by) VALUES (%s,%s,%s,'material','v1','商品说明书审核资料','scope',"
                "'source','document','owner','owner',now(),now(),'owner')",
                (environment, organization, material),
            )
            task_sql = (
                "INSERT INTO pharmacy.pharmacy_task "
                "(environment_id,organization_id,task_id,task_number,subject,purpose,material_id,"
                "pharmacist_id,pharmacist_name,created_at,updated_at,created_by) "
                "VALUES (%s,%s,%s,%s,'subject','purpose',%s,'owner','owner',now(),now(),'owner')"
            )
            cursor.execute(task_sql, (environment, organization, task, str(uuid.uuid4()), material))
            cursor.execute(
                task_sql, (environment, organization, str(uuid.uuid4()), str(uuid.uuid4()), None)
            )
            review_sql = (
                "INSERT INTO pharmacy.pharmacy_review "
                "(environment_id,organization_id,review_id,material_id,task_id,conclusion,decision,"
                "basis,verified,reviewer_id,reviewer_name,reviewed_at) VALUES "
                "(%s,%s,%s,%s,%s,'资料版本一致','确认当前记录','basis',true,'owner','owner',now())"
            )
            cursor.execute(
                review_sql, (environment, organization, str(uuid.uuid4()), material, task)
            )
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            for values in (
                (environment, str(uuid.uuid4()), str(uuid.uuid4()), material, task),
                (str(uuid.uuid4()), organization, str(uuid.uuid4()), material, task),
                (environment, organization, str(uuid.uuid4()), str(uuid.uuid4()), task),
            ):
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(review_sql, values)
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    task_sql,
                    (environment, str(uuid.uuid4()), str(uuid.uuid4()),
                     str(uuid.uuid4()), material),
                )
        connection.rollback()


@pytest.mark.parametrize("statement", [
    "INSERT INTO fulfillment.fulfillment_event "
    "(environment_id,organization_id,event_id,fulfillment_id,source_event_id,source_version,kind,"
    "occurred_at,detail,applied,payload) VALUES (%s,%s,%s,%s,'source',1,'event',now(),"
    "'detail',true,'{}')",
    "INSERT INTO fulfillment.difference_record "
    "(environment_id,organization_id,difference_id,fulfillment_id,created_at,created_by,updated_at,"
    "difference_number,kind,quantity,unit,reason,status,responsible_id,responsible_name,"
    "source_flow) "
    "VALUES (%s,%s,%s,%s,now(),'owner',now(),'number','kind',1,'unit','reason','open',"
    "'owner','owner','source')",
    "INSERT INTO fulfillment.completion_review "
    "(environment_id,organization_id,review_id,fulfillment_id,reason,pending_items,actor_id,"
    "actor_name,created_at) VALUES (%s,%s,%s,%s,'reason','[]','owner','owner',now())",
])
def test_fulfillment_record_reference_scope(statement: str) -> None:
    environment, organization, fulfillment = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO fulfillment.fulfillment_record "
                "(environment_id,organization_id,fulfillment_id,created_at,created_by,updated_at,"
                "fulfillment_number,document_number,sku,product_name,store_id,store_name,warehouse,"
                "unit,ordered_quantity,shipped_quantity,received_quantity,status,quality_state,"
                "source_system,responsible_id,responsible_name,last_event_at) VALUES "
                "(%s,%s,%s,now(),'owner',now(),'number','document','sku','product','store',"
                "'store','warehouse','unit',1,0,0,'open','ready','source','owner','owner',now())",
                (environment, organization, fulfillment),
            )
            cursor.execute(statement, (environment, organization, str(uuid.uuid4()), fulfillment))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (environment, str(uuid.uuid4()), str(uuid.uuid4()), fulfillment)
                )
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (str(uuid.uuid4()), organization, str(uuid.uuid4()), fulfillment)
                )
        connection.rollback()


@pytest.mark.parametrize("statement", [
    "INSERT INTO fulfillment.source_document "
    "(environment_id,organization_id,document_id,request_id,created_at,created_by,updated_at,"
    "document_number,source_system,source_event_id,source_version,state,issued_at,payload) VALUES "
    "(%s,%s,%s,%s,now(),'owner',now(),'document','source','event','v1','ready',now(),'{}')",
    "INSERT INTO fulfillment.execution_event "
    "(environment_id,organization_id,event_id,request_id,sequence,kind,title,detail,state_label,"
    "occurred_at,actor_id,applied) VALUES (%s,%s,%s,%s,1,'kind','title','detail','state',"
    "now(),'owner',true)",
    "INSERT INTO fulfillment.receipt_evidence "
    "(environment_id,organization_id,evidence_id,request_id,source_event_id,request_number,"
    "input_summary,output_summary,result_at,checks,passed_count,total_count,integrity_state,"
    "evidence_ref) VALUES (%s,%s,%s,%s,'event','number','input','output',now(),'[]',0,0,"
    "'ready','evidence')",
])
def test_fulfillment_request_reference_scope(statement: str) -> None:
    environment, organization, request = (str(uuid.uuid4()) for _ in range(3))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO fulfillment.source_request "
                "(environment_id,organization_id,request_id,created_at,created_by,updated_at,"
                "request_number,case_id,case_number,approval_id,approval_number,"
                "approval_parameter_digest,idempotency_key,parameter_digest,sku,product_name,"
                "store_id,store_name,quantity,unit,unit_price,amount,approver_id,approver_name,"
                "approval_valid_until,approval_decided_at,state,source_version,approval_status,"
                "current_stock,stock_unit,stock_as_of,checks) VALUES "
                "(%s,%s,%s,now(),'owner',now(),'number','case','case','approval','approval',"
                "'digest','key','digest','sku','product','store','store',1,'unit',1,1,'owner',"
                "'owner',now(),now(),'ready','v1','approved',1,'unit',now(),'[]')",
                (environment, organization, request),
            )
            cursor.execute(statement, (environment, organization, str(uuid.uuid4()), request))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (environment, str(uuid.uuid4()), str(uuid.uuid4()), request)
                )
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(
                    statement, (str(uuid.uuid4()), organization, str(uuid.uuid4()), request)
                )
        connection.rollback()


@pytest.mark.parametrize("statement,parent_kind", [
    ("INSERT INTO data.source_quality_rule "
     "(environment_id,organization_id,source_id,frequency,watermark_field,key_fields,"
     "null_ratio_limit,duplicate_ratio_limit,maximum_age_seconds,deletion_policy,updated_at,"
     "updated_by) VALUES (%s,%s,%s,'daily','updated','[]',0,0,1,'policy',now(),'owner')", "source"),
    ("INSERT INTO data.data_consumer "
     "(environment_id,organization_id,source_id,consumer_id,ordinal,name,kind,revision,owner_name,"
     "impact) VALUES (%s,%s,%s,'consumer',0,'name','kind','v1','owner','impact')", "source"),
    ("INSERT INTO data.data_table "
     "(environment_id,organization_id,source_id,table_id,name,owner_name,scope,version,primary_key,"
     "row_policy,field_definitions,record_count,created_at,updated_at) VALUES "
     "(%s,%s,%s,'child','name','owner','scope','v1','id','policy','[]',0,now(),now())", "source"),
    ("INSERT INTO data.data_record "
     "(environment_id,organization_id,table_id,record_id,values,status,source_version,created_at,"
     "updated_at) VALUES (%s,%s,%s,'record','{}','active','v1',now(),now())", "table"),
    ("INSERT INTO data.data_table_candidate "
     "(environment_id,organization_id,table_id,candidate_id,primary_key,row_policy,"
     "field_definitions,created_at,created_by,version) VALUES "
     "(%s,%s,%s,'candidate','id','policy','fields',now(),'owner',1)", "table"),
])
def test_data_parent_references_scope(statement: str, parent_kind: str) -> None:
    environment, organization, source, table = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO data.source_connection "
                "(environment_id,organization_id,source_id,name,kind,system,owner_name,scope,"
                "frequency,watermark_field,key_fields,license,api_id,credential_ref,schema_version,"
                "status,created_at,updated_at) VALUES (%s,%s,%s,'source','REST_API','system',"
                "'owner','scope','daily','updated','[]','license','api','credential','v1',"
                "'NORMAL',now(),now())", (environment, organization, source),
            )
            cursor.execute(
                "INSERT INTO data.data_table "
                "(environment_id,organization_id,source_id,table_id,name,owner_name,scope,version,"
                "primary_key,row_policy,field_definitions,record_count,created_at,updated_at) "
                "VALUES (%s,%s,%s,%s,'name','owner','scope','v1','id','policy','[]',0,now(),now())",
                (environment, organization, source, table),
            )
            parent = source if parent_kind == "source" else table
            cursor.execute(statement, (environment, organization, parent))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            cursor.execute("SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(statement, (environment, str(uuid.uuid4()), parent))
            cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                cursor.execute(statement, (str(uuid.uuid4()), organization, parent))
        connection.rollback()


@pytest.mark.parametrize("statement", [
    "INSERT INTO data.sync_checkpoint "
    "(environment_id,organization_id,source_id,batch_id,partition_key,cursor_ref,source_version,"
    "watermark,verified_at) VALUES (%s,%s,%s,%s,'partition','cursor','v1','watermark',now())",
    "INSERT INTO data.structure_change "
    "(environment_id,organization_id,source_id,batch_id,change_id,ordinal,field,change,"
    "compatibility,impact,status) VALUES (%s,%s,%s,%s,'change',0,'field','change',"
    "'compatible','impact','ready')",
])
def test_data_batch_references_scope(statement: str) -> None:
    environment, organization, source, batch = (str(uuid.uuid4()) for _ in range(4))
    with psycopg.connect(os.environ["SENLY_SCOPE_TEST_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO data.source_connection "
                "(environment_id,organization_id,source_id,name,kind,system,owner_name,scope,"
                "frequency,watermark_field,key_fields,license,api_id,credential_ref,schema_version,"
                "status,created_at,updated_at) VALUES (%s,%s,%s,'source','REST_API','system',"
                "'owner','scope','daily','updated','[]','license','api','credential','v1',"
                "'NORMAL',now(),now())", (environment, organization, source),
            )
            cursor.execute(
                "INSERT INTO data.sync_batch "
                "(environment_id,organization_id,batch_id,source_id,mode,read_count,accepted_count,"
                "quarantined_count,deduplicated_count,status,started_at,finished_at,watermark,"
                "reason,counts_reconciled) VALUES (%s,%s,%s,%s,'FULL',0,0,0,0,'SUCCEEDED',"
                "now(),now(),'watermark','reason',true)",
                (environment, organization, batch, source),
            )
            cursor.execute(statement, (environment, organization, source, batch))
            if os.getenv("SENLY_SEED_LEGACY") == "1":
                connection.commit()
                pytest.skip("历史数据已写入，升级后单独执行行为检查")
            if statement.startswith("INSERT INTO data.structure_change"):
                cursor.execute(
                    "DELETE FROM data.structure_change WHERE environment_id=%s "
                    "AND organization_id=%s AND change_id='change'", (environment, organization)
                )
            cursor.execute("SAVEPOINT foreign_scope")
            for values in (
                (environment, str(uuid.uuid4()), source, batch),
                (str(uuid.uuid4()), organization, source, batch),
                (environment, organization, str(uuid.uuid4()), batch),
            ):
                with pytest.raises(psycopg.errors.ForeignKeyViolation):
                    cursor.execute(statement, values)
                cursor.execute("ROLLBACK TO SAVEPOINT foreign_scope")
        connection.rollback()
