import {Link} from "react-router";
import {useContext} from "react";
import {SectionRoute} from "../app/section-route";
import {evaluationPage, projectTabHref, projectTabs} from "../app/routes";

export function ProjectDetailTabs() {
  const route = useContext(SectionRoute);
  if (!route?.params.get("project") || ![
    "D05","D06","D07","D09","D10","D11","D12","D13","D14","D15",
    "F03","F04","F05","F06","F13","F14",
  ].includes(route.screen_id)) return null;
  return <ProjectTabs id={route.screen_id} params={route.params} />;
}

export function ProjectTabs({id, params}: {id: string; params: URLSearchParams}) {
  const current = evaluationPage(id) ? "J01" : ["D04","D08","D12","D13","D14","F07"].includes(id) ? "D08" :
    ["D05","D06"].includes(id) ? "D05" : ["D02","D03","D09"].includes(id) ? id : "F02";
  return <nav className="section-nav persistent-secondary nav7-secondary" aria-label="当前项目功能">
    {projectTabs.map(([key,label]) => <Link key={key} to={projectTabHref(key,params)}
      className={key === current ? "section-link selected" : "section-link"}
      aria-current={key === current ? "page" : undefined}>{label}</Link>)}
  </nav>;
}
