import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { getContextTerms } from "./api";
import { StateView } from "./support";

const termsScreen: ScreenDefinition = {
  screen_id: "L05",
  title: "服务条款与隐私说明",
  module: "系统入口",
  layout: "detail",
  fields: [],
  sections: [],
  primary_action: "员工登录",
  role: "员工",
};

export function PublicTermsPage() {
  return (
    <DetailScreen
      screen={termsScreen}
      fields={[
        { name: "版本", value: "待发布" },
        { name: "生效日期", value: "待发布" },
      ]}
      document={{
        tag: "服务资料",
        title: termsScreen.title,
        body: <p>正式服务条款与隐私文本待企业提供。</p>,
      }}
      actions={
        <>
          <Link className="button" to="/H01">业务工作台</Link>
          <Link className="button primary" to="/L01">员工登录</Link>
        </>
      }
    />
  );
}

export function TermsPage({ context, api }: ScreenProps) {
  const terms = useQuery({
    queryKey: resourceKey(context, "context-terms"),
    queryFn: ({ signal }) => getContextTerms(api, signal),
  });
  const fields: FieldEntry[] = terms.data
    ? [
        { name: "版本", value: terms.data.version_label },
        { name: "生效日期", value: terms.data.effective_date },
      ]
    : [];
  return (
    <StateView pending={terms.isPending} error={terms.error}>
      {terms.data ? (
        <DetailScreen
          screen={termsScreen}
          fields={fields}
          document={{
            tag: "服务资料",
            title: terms.data.title,
            body: <p>{terms.data.body}</p>,
          }}
          primaryHref="#L01"
        />
      ) : null}
    </StateView>
  );
}
