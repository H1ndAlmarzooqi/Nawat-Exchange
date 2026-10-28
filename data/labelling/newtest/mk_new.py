import json
def B(id, title, sector, desc, reqs, rel, near, split='test2'):
    return dict(id=id, title=title, sector=sector, description=desc,
        requirements=[dict(id=f'R{i+1}', text=t, mandatory=m) for i,(t,m) in enumerate(reqs)],
        relevant=rel, near_misses=near, split=split)
Y,N=True,False
new=[
B('N1','Permit and licence applications for a municipality ("Company Al Dhafra Municipality")','Government services · UAE',
 'A municipality receives building-permit and trade-licence applications as scanned forms, some filled in by hand, and wants them sorted, checked for missing information, and applicants answered on WhatsApp in Arabic.',
 [('Classify each incoming application into one of about 30 permit and licence types',Y),('Read handwritten Arabic entries on scanned forms',Y),('Tell the applicant about missing documents at the moment they submit',Y),('Applicants can ask about the status of their application on WhatsApp, in Arabic',Y),('All applicant data is kept in a UAE government cloud',Y)],
 ['P10','P11','P9'],['P1','P8']),
B('N2','Ground operations at an international airport ("Company Dalma Airports")','Aviation & transport · UAE',
 'An airport operator wants arriving aircraft assigned to stands automatically, baggage-conveyor motors watched for early signs of failure, and spare parts for the baggage system ordered before they run out.',
 [('Assign each arriving flight to a stand using live flight and runway data',Y),('Predict baggage-conveyor motor failures from vibration readings',Y),('Forecast spare-parts use for the baggage system and raise purchase requests automatically',Y),("Every system must be hosted in the airport's own data centre",Y),('Only systems already running in live operation elsewhere are acceptable',Y)],
 ['P29','P18','P13'],['P30','P4']),
B('N3','Grocery delivery app ("Company Tamr Fresh")','Retail & e-commerce · Saudi Arabia',
 'An online grocery app wants a personalised home screen, search that understands Arabic dialects and misspellings, and card payments screened for fraud before they go through.',
 [('Home-screen product suggestions update with what the shopper clicks during the session',Y),('Search understands Gulf and Egyptian Arabic and corrects misspellings',Y),('Every card payment is scored for fraud before it is approved',Y),('Customer data is processed inside Saudi Arabia only',Y),('Gains are proven with A/B tests against the current home screen',N)],
 ['P28','P2','P23'],['P27','P25']),
]
P=json.load(open('profiles.json'))
for b in new: print(b['id'], sum(len(P[p]['components']) for p in b['relevant'])*len(b['requirements']))
json.dump(new, open('briefs_new.json','w'), indent=1, ensure_ascii=False)
