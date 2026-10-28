import json,collections
L='/tmp/claude-0/-home-claude/868de9cb-b01c-5b81-a806-e137a854b705/scratchpad/lab/'
N='no_bearing';RU='reusable';AD='adaptable';CF='conflict';UK='unknown'
def nb(): return (N,None,"Nothing in this component relates to this requirement.")
T={}
def s(b,p,c,rows): T[(b,p,c)]=rows
s('B1','P1','C1.1',[(RU,'Q1.4',"Email intake and OCR with signature detection extract fields and signing status from PDFs."),
 (UK,None,"Only English tickets are stated; Arabic handling is not described."),
 (UK,None,"The AWS region of the pipeline is not stated."),nb(),
 (CF,'Q1.3',"Built on Amazon AWS services, not the required Microsoft Azure tenant."),nb(),nb()])
s('B1','P1','C1.2',[(RU,'Q1.6',"The LLM pulls key values from the converted document text."),
 (UK,None,"Model is unnamed and only English tickets are stated, so Arabic ability is unknown."),
 (UK,None,"Where the extraction model runs is not stated."),nb(),
 (CF,'Q1.6',"Runs on Amazon Bedrock, an AWS service, not Azure."),nb(),nb()])
s('B1','P1','C1.3',[nb(),nb(),(UK,None,"Region of the database is not stated."),
 (AD,'Q1.7',"Writes results to a database; the output integration could be pointed at SAP instead."),
 (CF,'Q1.7',"Uses Amazon RDS on AWS, not Azure."),nb(),nb()])
s('B1','P1','C1.4',[nb()]*7)
s('B1','P4','C4.1',[nb(),nb(),(CF,'Q4.S1',"All prediction workloads are hosted in AWS Ireland, outside the UAE."),nb(),
 (CF,'Q4.4',"Models are trained on Amazon SageMaker, an AWS service."),
 (AD,'Q4.7',"Same model type is retrained per equipment type, so it can be retrained on crane sensor data."),nb()])
s('B1','P4','C4.2',[nb(),nb(),(CF,'Q4.S1',"Data processing runs in the AWS Ireland region, outside the UAE."),nb(),
 (CF,'Q4.5',"Uses AWS Glue, an AWS service, not Azure."),
 (AD,'Q4.3',"Sensor-data processing can be pointed at crane sensor feeds."),nb()])
s('B1','P4','C4.3',[nb(),nb(),(CF,'Q4.S1',"The data hub is hosted in AWS Ireland, outside the UAE."),nb(),
 (CF,'Q4.S1',"Hub is hosted on AWS, not the group's Azure tenant."),
 (AD,'Q4.6',"The shared hub hosts prediction applications that could run on crane data."),
 (UK,None,"Behaviour during site network loss is not stated.")])
s('B1','P4','C4.4',[nb()]*7)
s('B1','P5','C5.1',[nb(),nb(),(UK,None,"Where the model is trained and hosted is not stated beyond AWS."),nb(),
 (CF,'Q5.2',"Trained with Amazon SageMaker on AWS, not Azure."),nb(),nb()])
s('B1','P5','C5.2',[nb(),nb(),(UK,None,"Cloud region for device management is not stated."),nb(),
 (CF,'Q5.3',"Cloud device management uses AWS IoT Core, not Azure."),
 (AD,'Q5.1',"Edge inference setup could host a different model, but the shown model is defect detection."),
 (RU,'Q5.4',"Edge design is built to keep working when the external network disconnects.")])
s('B1','P5','C5.3',[nb(),nb(),(UK,None,"Hosting location of the dashboard is not stated."),nb(),
 (UK,None,"Open-source dashboard hosting is not stated, so Azure fit is unknown."),nb(),nb()])
s('B2','P8','C8.1',[nb(),nb(),(RU,'Q8.7',"Two-way link to the Cerner platform reflects every booked, changed or cancelled appointment immediately."),
 (UK,None,"Data hosting location is not stated."),nb()])
s('B2','P8','C8.2',[(RU,'Q8.6',"Verified WhatsApp Business API channel is already in live use."),nb(),nb(),
 (UK,None,"Where WhatsApp conversation data is stored is not stated."),nb()])
s('B2','P8','C8.3',[nb(),(UK,None,"Languages of the FAQ assistant are not stated."),nb(),
 (UK,None,"Where the FAQ model runs is not stated."),nb()])
s('B2','P8','C8.4',[(RU,'Q8.4',"Automated booking, modification and cancellation of appointments is live."),nb(),
 (RU,'Q8.7',"Booked, changed or cancelled appointments are immediately reflected in connected systems including Cerner."),
 (UK,None,"Where the workflow runs is not stated."),
 (UK,None,"Handover to a human agent is not described.")])
s('B2','P9','C9.1',[(AD,'Q9.3',"Chatbot could be configured for appointment tasks, but booking is not shown."),
 (UK,None,"Languages are not stated."),
 (AD,'Q9.3',"Chatbot would need an integration to Cerner; none is shown."),
 (UK,None,"Where the model is hosted is not stated."),nb()])
s('B2','P9','C9.2',[(AD,'Q9.2',"WhatsApp is already an integrated channel; booking flows would need adding."),nb(),
 (AD,'Q9.1',"Built on a Microsoft CRM; could be connected to Cerner instead."),
 (UK,None,"Hosting region is not stated."),
 (UK,None,"Cross-channel continuity is stated, but handover to a human is not.")])
s('B2','P9','C9.3',[nb(),nb(),nb(),nb(),(UK,None,"Staffing to demand is stated; handover without repetition is not.")])
s('B2','P9','C9.4',[nb()]*5)
s('B2','P6','C6.1',[nb(),(UK,None,"Languages of the assistant are not stated."),nb(),
 (CF,'Q6.S1',"Assistant and conversation data are hosted in Azure Central India, outside the UAE."),nb()])
s('B2','P6','C6.2',[nb(),nb(),nb(),
 (CF,'Q6.S1',"Conversation data is hosted in Azure Central India, outside the UAE."),
 (UK,None,"Human handover is not described.")])
s('B2','P6','C6.3',[nb()]*5)
s('B2','P2','C2.1',[nb(),(RU,'Q2.5',"LLM interprets nuanced Arabic dialect phrases with 92 percent accuracy; English was the prior baseline."),nb(),
 (UK,None,"Model hosting region is not stated."),nb()])
s('B2','P2','C2.2',[nb(),(UK,None,"Language of spelling correction is not stated."),nb(),
 (UK,None,"Where the correction runs is not stated."),nb()])
s('B2','P2','C2.3',[nb(),nb(),nb(),(UK,None,"Private network is stated but the region is not."),nb()])
s('B2','P2','C2.4',[nb(),(RU,'Q2.5',"Measured 92 percent accuracy on Arabic dialect queries supports the language requirement."),nb(),nb(),nb()])
s('B2','P7','C7.1',[nb(),(UK,None,"Languages are not stated."),nb(),(UK,None,"Azure region is not stated."),nb()])
s('B2','P7','C7.2',[nb(),nb(),nb(),(UK,None,"Azure region is not stated."),
 (AD,'Q7.2',"Persistent conversation memory could carry context to a human agent.")])
s('B2','P7','C7.3',[nb(),nb(),(AD,'Q7.8',"Transactional workflows exist for banking systems; they could be connected to Cerner."),
 (UK,None,"Where the workflows run is not stated."),nb()])
s('B2','P7','C7.4',[nb()]*5)
B={b['id']:b for b in json.load(open(L+'briefs.json'))}
P=json.load(open(L+'profiles.json'))
for bid in ('B1','B2'):
    out=[]
    for pid in B[bid]['relevant']:
        for c in P[pid]['components']:
            rows=T[(bid,pid,c['id'])]
            assert len(rows)==len(B[bid]['requirements']),(bid,pid,c['id'])
            for r,(lab,ev,ra) in zip(B[bid]['requirements'],rows):
                if ev and ev!='MATURITY': assert ev in P[pid]['passages'],(ev,pid)
                out.append(dict(row_id=f"{bid}-{r['id']}-{pid}-{c['id']}",label=lab,evidence=ev,rationale=ra,optional_flag=False if r['mandatory'] else (lab==CF)))
    exp=sum(len(P[p]['components']) for p in B[bid]['relevant'])*len(B[bid]['requirements'])
    assert len(out)==exp==len({o['row_id'] for o in out})
    json.dump(out,open(L+f'pass2_{bid}.json','w'),indent=1,ensure_ascii=False)
    print(bid,len(out),dict(collections.Counter(o['label'] for o in out)))
