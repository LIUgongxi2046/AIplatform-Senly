/** 原型 `icon()` 生成的图标节点，来源 app.js:8。 */
export function Icon({ name, alt = "" }: { name: string; alt?: string }) {
  return (
    <img
      src={`/prototype/assets/icons/${name}.svg`}
      alt={alt}
      width={18}
      height={18}
    />
  );
}

/** 原型 `ip()` 生成的助手形象，来源 app.js:9。 */
export function IpArt({ className }: { className: string }) {
  return (
    <img
      className={className}
      src="/prototype/assets/master/ip-welcome.png"
      alt="Senly 助手"
    />
  );
}
