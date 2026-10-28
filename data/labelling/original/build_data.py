import json, re
P = json.load(open('profiles_6_31.json'))
md = open('profiles.md').read()
for pid, p in P.items():
    b = md.split(f'### {p["title"]}',1)[1].split('\n')
    paras = [l for l in b if l.strip()]
    p['source_line'] = paras[0]; p['summary'] = paras[1]
P['P6']['components'][1]['passage_ids'].append('Q6.S1')
next(c for c in P['P25']['components'] if c['id']=='C25.2')['passage_ids'].append('Q25.S1')

def prof(pid, title, summary, comps, passages):
    return dict(id=pid, title=title, summary=summary, known='', source_line='',
        components=[dict(id=c[0], kind=c[1], description=c[2], passage_ids=c[3]) for c in comps],
        passages={k: dict(text=v[0], provenance=v[1]) for k,v in passages.items()})
pub='public'; syn='synthetic'
T = {}
T['P1'] = prof('P1','P1 · Shipping-ticket extraction ("Company Quarry")',
 'A building-materials group receives ship tickets by email from its facilities, runs OCR with layout and signature detection, converts the result to markdown, and uses an LLM to pull key values into a database.',
 [('C1.1','data pipeline','email intake, OCR with layout and signatures, markdown conversion; AWS-native services',['Q1.3','Q1.4','Q1.5','Q1.S1']),
  ('C1.2','model','LLM extraction of key values from the markdown; model not named',['Q1.6','Q1.8']),
  ('C1.3','integration','writes results to a PostgreSQL database',['Q1.7']),
  ('C1.4','evaluation asset','before/after baseline (old system read 30–40% accurately)',['Q1.2'])],
 {'Q1.1':("The company was processing 100,000–300,000 ship tickets per month across more than 200 facilities.",pub),
  'Q1.2':("It could only accurately read 30–40% of the documents",pub),
  'Q1.3':("The end-to-end workflow uses Amazon Simple Email Service (Amazon SES) to receive ship tickets",pub),
  'Q1.4':("The system sends PDF files to Amazon Textract using the Start Document Analysis API with Layout and Signature features.",pub),
  'Q1.5':("Amazon Textract results are processed by an AWS Lambda microservice.",pub),
  'Q1.6':("The markdown is passed to Amazon Bedrock, which efficiently extracts key values from the markdown text.",pub),
  'Q1.7':("The orchestrator saves the results to their Amazon Relational Database Service (Amazon RDS) for PostgreSQL database.",pub),
  'Q1.8':("With this approach, Oldcastle can process documents at less than $0.04 per page",pub),
  'Q1.9':("Oldcastle is exploring potential expansion to other use cases such as AP invoice processing",pub),
  'Q1.S1':("All ship tickets processed by the system are in English.",syn)})
P['P1']=T['P1']
P['P1']['components'][1]['passage_ids'].append('Q1.S1')
P['P2'] = prof('P2','P2 · Arabic dialect search ("Company Dune")',
 'A UAE places-discovery app replaced an English-only in-house search model with an LLM on a managed cloud service so users can search in different Arabic dialects, with spelling correction.',
 [('C2.1','model','hosted LLM for dialect-aware query understanding; third-party hosted model',['Q2.3','Q2.5']),
  ('C2.2','data pipeline','query spelling correction',['Q2.6']),
  ('C2.3','architecture','model access through a private cloud network',['Q2.4']),
  ('C2.4','evaluation asset','model selection by comparing several LLMs, plus the two accuracy figures',['Q2.3','Q2.5','Q2.6'])],
 {'Q2.1':("Search functionality didn't consider the city's cultural mix and the variety of Arabic dialects used by residents.",pub),
  'Q2.2':("With our in-house search model processing data in English,",pub),
  'Q2.3':("Places tested multiple large language models (LLMs) on Amazon Bedrock before adopting Claude 3.5 Sonnet.",pub),
  'Q2.4':("Moreover, with Amazon Bedrock operating over an Amazon Virtual Private Cloud",pub),
  'Q2.5':("our app could interpret nuanced phrases in Arabic with an impressive 92 percent accuracy",pub),
  'Q2.6':("corrected misspelled data with 95 percent accuracy.",pub)})
P['P2']['components'][0]['passage_ids'].insert(0,'Q2.1')
P['P3'] = prof('P3','P3 · Destination suggestions ("Company Falcon")',
 'A ride-hailing app predicts where a rider is likely going and shows a shortlist of destinations, using a gradient-boosted model on location, time and past interactions.',
 [('C3.1','model','gradient-boosted ranking of likely destinations',['Q3.1','Q3.2']),
  ('C3.2','data pipeline','feature set from location, time and interaction history; needs per-user location history',['Q3.3']),
  ('C3.3','architecture','low-latency online prediction service across 15 countries',['Q3.4','Q3.5'])],
 {'Q3.1':("we simply give them a shortlist of most probable locations to choose from.",pub),
  'Q3.2':("CatBoost comes into play with its superpower of handling categorical features.",pub),
  'Q3.3':("the most relevant features are location, time, and users' interactions with the location at particular times of day.",pub),
  'Q3.4':("in all 15 of the countries in which we're present",pub),
  'Q3.5':("exceeds all expectations providing our customers with a single-digit response time.",pub)})
P['P4'] = prof('P4','P4 · Power-plant equipment failure prediction ("Company Turbine")',
 'An energy group predicts failures of thermal power-plant equipment (valves, pumps, heat exchangers) from IoT sensor data, training many models on a managed ML platform over a shared data lake.',
 [('C4.1','model','many per-equipment failure-prediction models; trained per equipment type',['Q4.2','Q4.7']),
  ('C4.2','data pipeline','sensor data processed with Spark on a managed service',['Q4.3','Q4.5']),
  ('C4.3','architecture','shared group data lake that several applications run on; hosted in the EU (synthetic)',['Q4.6','Q4.S1']),
  ('C4.4','evaluation asset','business-value estimate',['Q4.8'])],
 {'Q4.1':("Robin Analytics is aimed at equipment within the Group's thermal power plants",pub),
  'Q4.2':("a great diversity of types of equipment, including several types of valves, pumps, and heat exchangers",pub),
  'Q4.3':("take advantage of the data generated by IoT sensors",pub),
  'Q4.4':("Amazon SageMaker is a key service for us.",pub),
  'Q4.5':("AWS Glue allows us to run Spark easily and inexpensively with dynamic scalability.",pub),
  'Q4.6':("the Common Data Hub, the Group's distributed data lake on which Agathe and Robin Analytics now operate",pub),
  'Q4.7':("More than 1,000 prediction models developed and trained in a short time",pub),
  'Q4.8':("Estimated savings of €800,000 per year for the Group's business units",pub),
  'Q4.S1':("The data hub and all prediction workloads are hosted in the AWS Europe (Ireland) region.",syn)})
P['P5'] = prof('P5','P5 · Edge defect inspection ("Company Forge")',
 'A vendor reference design for factory quality control: object-detection models trained in the cloud run on an edge computer next to the line, keep working if the network drops, and feed a central dashboard. Prototype, not a named deployment.',
 [('C5.1','model','SSD object detectors for defects',['Q5.2']),
  ('C5.2','architecture','edge inference with cloud device management, tolerant to network loss; needs on-site GPU hardware',['Q5.1','Q5.3','Q5.4','Q5.5']),
  ('C5.3','integration','open-source central dashboard',['Q5.6'])],
 {'Q5.1':("we use a Jetson Xavier AGX edge computer with two ML models",pub),
  'Q5.2':("We have trained Single Shot Multibox Detector (SSD) algorithms using Amazon SageMaker",pub),
  'Q5.3':("deployed on the edge using AWS IoT Core",pub),
  'Q5.4':("to prevent issues that can be generated by external network disconnection",pub),
  'Q5.5':("The current inference rate is under 200ms per image",pub),
  'Q5.6':("we are going to use Thingsboard, an open-source IoT platform for data visualization",pub)})
mat = {'P5':'prototype','P14':'R&D','P22':'testing','P11':'live, figures projected','P12':'live, scaling','P17':'live, benefits expected','P19':'live in one country'}
for pid,p in P.items(): p['maturity']=mat.get(pid,'live')
for p in P.values():
    for c in p['components']:
        for i in c['passage_ids']: assert i in p['passages'], (p['id'],c['id'],i)
json.dump(P, open('profiles.json','w'), indent=1, ensure_ascii=False)
print(len(P), sum(len(p['components']) for p in P.values()))
