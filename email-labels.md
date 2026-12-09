# Email request annotation guide

For each reviewed email, record one `request_class` for the sender's primary request and list all matching Professional Services offerings in `ps_service`. Use the exact English values below. The class names are dataset labels. The service names come from the [service catalog snapshot](data/professional-services/README.md).

## Request classes

| `request_class` | Choose when the sender wants… |
| --- | --- |
| `PS / Education` | Instructor-led team training, a workshop, or an adapted curriculum. A quote for a named workshop belongs here. |
| `PS / Consultancy` | Expert advice, an assessment, or a plan that the customer's team will implement. |
| `PS / Deployment` | Hands-on help installing, configuring, upgrading, or migrating a system as a planned project. |
| `PS / Custom Development` | A working plugin, integration, or agent built for the customer, including joint development. For a concrete capability that can be delivered as a plugin, an explicit offer to pay for or co-fund its development normally routes here. Willingness to buy a license once the feature ships is a different signal. |
| `PS / Access Pass` | To buy or renew the pass, check credits, or understand redemption terms. For a specific service paid for with credits, classify the requested work. |
| `PS / General Inquiry` | To explore PS offerings or discuss a tailored engagement whose type is still unclear. |
| `Technical Support` | Troubleshooting, service restoration, or an explanation of existing product behavior. Also includes requests for paid customization when the product support team explicitly accepts them for assessment. See [YouTrack’s guidance on custom solutions](https://blog.jetbrains.com/youtrack/2024/09/youtrack-introduces-apps/). |
| `Product Feature Request` | A change to the JetBrains product itself. Use this for product suggestions without a request to commission or fund the work. |
| `Sales and Licensing` | Product selection, license pricing, purchasing, subscriptions, or renewal. |
| `Billing and Orders` | Help with a specific order, invoice, charge, refund, or billing correction. |
| `Account and Access` | Help signing in, recovering an account, or accessing an existing license. |
| `Consulting Partner Referral` | A suitable external implementation partner for a customer project, such as YouTrack workflow customization. |
| `Partner Program Inquiry` | To become a JetBrains partner. |
| `Marketplace Support` | Help publishing, selling, or maintaining a listing on JetBrains Marketplace. |
| `Education Programs` | Student or teacher licensing, academic programs, or institutional access. |
| `Security Report` | To report a suspected vulnerability or security incident. |
| `Legal and Privacy` | Help with data rights, privacy requests, or legal terms. |
| `Careers` | Information about jobs, internships, or an application. |
| `Marketing and Community` | Press contact, event sponsorship, speaking opportunities, or community collaboration. |
| `Spam or Unsolicited Outreach` | To send spam or pitch an unrelated product or service to JetBrains. |
| `Needs Clarification` | Help with an ambiguous request where a follow-up could change the route, such as a general inquiry about AI tools. |
| `Out of Scope` | A clearly defined outcome for which no suitable offering or route has been identified. |

## Service names

Use the service page title across all delivery variants. For example, advice on planning a TeamCity migration and hands-on migration assistance share a service name. Their request classes are `PS / Consultancy` and `PS / Deployment`, respectively.

- [Professional Services Access Pass](data/professional-services/services/access-pass/README.md)
- [AI Agents and Agentic Workflows Development](data/professional-services/services/ai-agents/README.md)
- [AI-Powered Development in JetBrains IDEs](data/professional-services/services/ai-powered-development/README.md)
- [Custom Plugin Development](data/professional-services/services/custom-plugin-development/README.md)
- [IDE Services Installation Support](data/professional-services/services/ide-services-installation/README.md)
- [Productivity with IntelliJ IDEA Workshop](data/professional-services/services/intellij-idea-training/README.md)
- [Kotlin Multiplatform Consulting](data/professional-services/services/kotlin-multiplatform-consulting/README.md)
- [MPS Consulting](data/professional-services/services/mps-consulting/README.md)
- [TeamCity Deployment and Migration](data/professional-services/services/teamcity-deployment-and-migration/README.md)

## Recording decisions

- For one match, enter the service title. For multiple matches, enter each distinct title in catalog-list order separated by ` | ` (a vertical bar with one space on each side). For example, a request to build a plugin and train the team in IntelliJ IDEA productivity can have `Custom Plugin Development | Productivity with IntelliJ IDEA Workshop`. Include each title only when the email supports that match.
- Use `NaN` only as a standalone value. Use the literal CSV value `NaN` for a reviewed request outside PS. Also use it when the route or service is still unclear and no specific offering can be matched.
- Leave both label fields empty until the review decision is agreed.
- Match the requested work independently of commercial feasibility. A required site visit, a tight deadline, or a request for free work can affect acceptance while the requested service remains identifiable.
