# 店铺页面与政策草案

Codex 按店铺和市场准备草案。先读取当前 `store-facts.json`，用 Shopify 实际设置、经营者确认、当地官方资料核对各项内容，再运行 `python3 scripts/factory.py pages SHOP MARKET input.json`。输入、佐证和输出均保存在当前店铺的私有目录。输出 `pages/MARKET.json` 包含事实版本、语言、必备页面和预期访问路径。

## 草案结构

顶层填写 `shop_domain`、`facts_version`、`country`、`language`、`market_path`、`market_applicability`、`pages`。`language` 与该市场的已确认值一致。`market_path` 填已读回的子目录（例如 `/fr-ca`），市场域名根路径填空字符串。真实店铺附 `market_path_evidence`，记录对应市场、已发布语言、实际域名及子目录。在多市场复用页面前核对 Shopify 的翻译与市场覆盖能力，以及该市场的页面定位、默认内容和回退逻辑。 [语言与市场域名](https://help.shopify.com/en/manual/markets/customizations/domains-and-languages) · [商家内容的市场翻译](https://shopify.dev/docs/apps/build/markets/manage-translated-content)

`market_applicability` 至少填写 `legal`（企业披露）与 `withdrawal`（法定撤销），并为其他适用的独立市场页面使用对应页面键。每条记录都包含 `status`（`required` 或 `not_applicable`）、官方 `source_url`、含时区的 `checked_at` 和说明适用对象及结论的 `rationale`。真实店铺附 `evidence`，指向店铺内的资料和核验记录。发现待核实或相互冲突的适用性时，先完成核实。`required` 页面需要随草案提交。将 `required_pages` 用于实际浏览器复核。

`pages` 按页面类型组织。每页填写 `title`、唯一的 `handle` 和 `sections`。每个正文项填写本地语言的 `heading` 和 `paragraphs` 文本列表。可填写 `seo_description`、`nav`（`header` 或 `footer`，默认 `footer`）及 `related_pages`（同市场草案内的其他页面键）。隐私、条款及按市场要求提交的附加页面在真实店铺需填写 `evidence`，记录该版本对应的实际设置、材料和确认依据。正文会渲染成转义后的 HTML，相关页面使用 Shopify 政策路径或页面路径。`blog` 是可选文章草案，`blog_handle` 为其实际所属博客的 handle。

## 必填正文项

按下表为每项写一段能够直接回答客户问题的内容。`{{company.support_email}}` 等引用在正文内展开为当前已确认的公开值。

| 页面 | 正文项与内容 |
| --- | --- |
| `about` | `merchant` 写 `brand.display_name`、`company.legal_name`。`assortment` 介绍实际商品、用途或选购范围。 |
| `contact` | `support` 写 `company.support_email`、`company.phone`、`company.public_contact_address`，说明如何获得订单和售后协助。 |
| `shipping` | `route` 写 `market.shipping.origin_country`、`market.shipping.carriers`。`timing` 写 `market.shipping.handling_days`、`market.shipping.transit_days`、`market.shipping.business_days`、`market.shipping.cutoff`。`charges` 写 `market.shipping.fee`、`market.shipping.duties`，说明实际费用、税费及适用范围。 |
| `returns` | `eligibility` 写 `market.returns.window_days`、`market.returns.starts_from`、`market.returns.conditions`、`market.returns.exclusions`。`request` 写 `market.returns.method`、`market.returns.shipping_payer`、`company.support_email`，说明如何取得退货地点和所需步骤。`refund` 写 `market.returns.refund_timeline`、`market.returns.refund_method`。 |
| `privacy` | `controller` 写 `company.legal_name` 和 `company.support_email`。`collection`、`purposes`、`sharing`、`cookies`、`retention`、`rights` 写实际收集的数据、使用目的、接收方、跟踪和偏好设置、保留方式、权利和行使途径。与实际应用、数据及隐私设置对照。使用 Shopify 增强服务时，用 `shopify_privacy_link` 填写 Shopify 官方消费者隐私政策的本地化链接文字。 |
| `terms` | `seller` 写 `company.legal_name`、`company.support_email`。`orders`、`prices`、`delivery`、`returns`、`rights` 写订单流程、价格与费用、交付、退货及市场消费者权利。按适用范围添加补充条款。 |
| `payment` | `methods` 写 `market.payment_methods`。`checkout` 说明结账核对、付款时间和订单确认等已确认的流程。 |
| `faq` | `delivery` 写 `market.shipping.handling_days`、`market.shipping.transit_days`。`returns` 写 `market.returns.window_days`、`market.returns.starts_from`、`market.returns.method`。`payment` 写 `market.payment_methods`。`support` 写 `company.support_email`。标题用当地顾客会问的问题。 |
| `legal`（适用时） | `identity` 写 `company.legal_name`、`company.jurisdiction`、`company.registration_id`。`contact` 写 `company.support_email`、`company.public_contact_address`。按当地要求补充已核实允许公开的经营者信息。 |
| `withdrawal`（适用时） | `scope`、`deadline`、`procedure`、`effects` 说明实际适用范围、明确的法定起算与时限、通知途径和撤销效果。其中 `procedure` 写 `company.support_email`，并按适用要求核对在线撤销功能和表单。 |

物流、门槛、时限、费率和联系方式用已确认值。`display_labels` 仅接受同一国家的可验证别名，如给 `market.shipping.origin_country` 填 `{"text":"Chine"}`，前提是实际发货国为 CN。其他需本地化的经营字段通过确认流程写回当前市场事实。仓库和私有退货地址的 `_ref` 字段只能用于内部核对。若当地或平台要求公开实际退货地址，先核实可公开的实际地址和字段，确认公开方式后再发布。商业退货、法定撤销、商品不合格的法定救济分别核实。 [Shopify 消费者保护指引](https://help.shopify.com/en/manual/compliance/legal/consumer-protection) · [欧盟消费者撤销权](https://europa.eu/youreurope/citizens/consumers/shopping/returns/index_en.htm) · [Google 退货政策要求](https://support.google.com/merchants/answer/14011730)

生成器检查结构、引用和链接格式。发布前逐段核对披露与实际做法、语言、法律适用性、地址用途和可见设置。Shopify 原生政策先核对自动生成内容和翻译，再在相应市场保存与读回。对客户侧的政策入口、结账入口、隐私偏好和撤销功能进行实际操作验证。 [Shopify 原生政策与链接](https://help.shopify.com/en/manual/checkout-settings/refund-privacy-tos) · [Shopify 客户隐私设置](https://help.shopify.com/en/manual/privacy-and-security/privacy/customer-privacy-settings/privacy-settings) · [Shopify 欧盟在线撤销功能](https://help.shopify.com/en/manual/compliance/legal/eu-right-of-withdrawal)

## 按实际销售市场写政策

先记录卖方登记地、顾客所在国及州、合同类型、商品和例外、处理订单的地点、实际发货地、实际退货目的地、启用的结账和跟踪服务。分别核对国内发货、跨境发货和跨境退回。货从中国寄出、由法国退货中心收货时，应分别使用两个确认值。遇到同一市场多条路线，说明每条路线适用的商品或区域，核实客户在下单前如何识别。

以下是政策研究的起点。运行时重读官方页面和当前有效的当地条文，记录日期、适用对象及例外。每家店按调查结论组织章节。

| 市场 | 重点问题及官方入口 |
| --- | --- |
| 美国 | 核实承诺的发货时间及延迟时通知、等待或取消退款的流程。按实际销售覆盖州、商品及隐私处理核对州规定。商业退货窗口注明起算日、商品状态和费用。[FTC 远程订购商品指南](https://www.ftc.gov/business-guidance/resources/business-guide-ftcs-mail-internet-or-telephone-order-merchandise-rule) |
| 法国 | 用 « droit de rétractation » 说明适用的撤销期限、起算、通知、返件费用和退款。另核实 « garantie légale de conformité »、经营主体披露和实际可用的消费调解渠道。[法国经济部撤销指南](https://www.economie.gouv.fr/particuliers/mes-droits-conso/bien-consommer/vente-distance-tout-savoir-sur-votre-droit-de-retractation) · [DGCCRF 电商检查事项](https://www.economie.gouv.fr/files/files/directions_services/dgccrf/documentation/Lettre_CetC/2022/commerce-ligne-consommateur-vigilance.pdf) |
| 德国 | 按经营者身份核实 Impressum 的法定名称、地址、代表人及适用的登记或税号。针对实际合同核对 Widerrufsbelehrung、例外与退回费用，把商品瑕疵救济和自愿退货分别写清。[DDG §5](https://www.gesetze-im-internet.de/ddg/__5.html) · [BGB §312g](https://www.gesetze-im-internet.de/bgb/__312g.html) |
| 波兰 | 用 « odstąpienie od umowy » 说明撤销通知和各类订单的起算点，用 « reklamacja » 说明商品不符时顾客可向谁申诉、如何办理及适用救济。[UOKiK 撤销期限](https://prawakonsumenta.uokik.gov.pl/prawo-odstapienia-od-umowy/terminy-odstapienie/) · [UOKiK 商品不符](https://prawakonsumenta.uokik.gov.pl/reklamacja/niezgodnosc/) |
| 其他市场 | 按经营者及顾客所在地检索当地消费者、隐私、海关和商品主管机构，加入本店必须说明的条款，保留法域、合同条件与核验记录。 |

真实草案用顶层 `market_review` 将市场调查关联到实际页面章节。每项填写 `source_url`、`checked_at`、`evidence`、`rationale`，沿用适用性记录格式。结论 `covered` 填写 `section`（如 `returns.request`）；若调查确认该事项不适用，填 `not_applicable` 并说明具体依据。顾客读到的本地化正文在该章节，调查依据保存在私有结果文件。多项证据可汇总在本店的单个核验记录内。

- 各市场核对 `return_route`、`defective_goods`、`privacy_choices`。退回路线须在退货正文交代顾客可采取的行动。适用时列明目的国、取得退货地址的方法、标签、邮费及责任。确认了公开字段 `market.returns.destination_country` 时，在关联章节引用。售后缺陷与顾客改变主意应按各自情形核对。隐私选项说明实际可用的同意、拒绝或权利请求入口。
- 发货国与顾客所在国不同时，核对 `import_charges` 并指向配送政策。查明配送费、进口税费、付款方、收取环节及是否有到付费用，按确认值说明。即使两地同属关税区，也要说明实际收费安排。
- 美国增查 `shipment_delay`、`state_disclosures`；法国增查 `consumer_mediation`、`conformity_guarantee`；德国增查 `provider_identification`、`withdrawal_notice`；波兰增查 `complaint_procedure`、`withdrawal_notice`。按店铺情况增加其他主题和章节。
- 逐页用目标市场的已发布语言阅读标题、正文、退款条件、币种、税费、导航及动态展开的事实。在手机上从商品页进入退款说明，匿名打开政策，GMC 注册前在资料包列明对应国家、商品例外、费用和期限；商家完成注册后，由员工对照 Merchant Center 实际设置复核。[Google 退货政策要求](https://support.google.com/merchants/answer/14011730)

完整建站在进入发布前按当前店铺和事实版本重读每个销售市场的原始草案、生成正文和证据文件。任一市场缺少必备内容，或正文与核验依据已变化时，先重新生成并复核该市场内容。现有网站的只读 GMC 资料流程从现场页面采证。
