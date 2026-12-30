# ============================================================
#  >>> DESTINATION: TheMostLocal/TRAPP2-ANALYTICS
#  >>> FILE PATH:   pipeline/person_names.py
#  z394 (Claude Duet) - WHICH WORD IS THE LAST NAME? (owner 12-30: 'some of these are displayed "(first name) (last name)" and
#  some others "(last name) (first name)" which isn't an issue but it needs to be understood as it could be one or the other
#  when mentioned in an article ... maybe we throw back through review when we see one for where it could be mismatched.')
#
#  What the filings do (2,266 companies, 12-30):
#    Form 4      the SEC's own register writes LAST FIRST MIDDLE; a few dozen people registered the other way round
#    8-K, 10-Q   prose: First M. Last
#    Form 144    typed by the filer: about half each way ('Mark Mitchell' and 'Schuller Steve' at one company, ULCC)
#    13D / 13G   typed by the filer: about one in five is LAST FIRST ('Peed Daniel', 'GOODMAN COREY S', 'Chen Yu')
#  Until z394 every Form 144 seller was turned round, so 'Mark Mitchell' showed as 'Mitchell Mark', and no 13D / 13G name was.
#
#  How a name is read here. Every spelling of one person at one company votes, and the votes are added up:
#    1. how the form writes names (SOURCE);
#    2. how often each word is a first name and how often a last name on the forms whose order is known - the lexicon, built
#       from our own Form 4, 8-K and 10-Q names (data/sec/names/lexicon.json), plus GIVEN, first names written down by hand;
#    3. what the spelling itself gives away: a comma ('Feinberg, Jeff'), an initial at the end ('DiSanto Fredrick D.'), one word
#       in capitals ('LEI Peng'), a title of address ('Sir Martin E. Franklin').
#  A clear majority settles it: the name is shown first name first, with the suffix last ('Robert E. Moritz Jr.'). Without
#  one ('Chen Yu': both words are both) the name is shown as filed, marked 'unsure', and Review asks which word is the last
#  name; that answer (said) then stands for every spelling. Nothing is guessed.
#
#  A last name alone ('Stedke' in ULCC's 10-Q) belongs to the one person with that last name at the company - assumed, said so
#  on the card, and undone by a 'Different people'. With two of them (a father and a son) nothing is assumed.
#
#  who(people, said) answers what a news reader or a profile page will ask: whom does 'Stedke', 'Stedke Trevor' or 'Mr. Trevor
#  Stedke' mean at this company? data/sec/names/<letter>.json holds every spelling of every person for it.
# ============================================================
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "sec" / "names"
LEX_FILE = DIR / "lexicon.json"
VERSION = 1

SOURCE = {"Form 4": 4.0, "8-K": -5.0, "10-Q": -5.0, "Form 144": -0.5, "13D/G": -1.4}      # > 0: the last name comes first (log odds)
SURE = 2.0                 # how clear the majority must be (log odds: about 7 to 1)

_GEN = {"jr": "Jr.", "sr": "Sr.", "ii": "II", "iii": "III", "iv": "IV"}
_HON = {"mr", "ms", "mrs", "dr", "miss", "sir", "prof", "dame", "lord"}
_DEG = {"md", "phd", "cpa", "esq", "ttee", "trustee", "cfa", "jd", "mba", "dds", "obe", "cbe"}
_PART = {"de", "da", "do", "dos", "das", "del", "della", "di", "du", "la", "le", "lo", "van", "von", "der", "den", "ter", "ten", "st", "el", "al",
         "bin", "ben", "abu", "dal", "san", "mac"}
ENTITY = re.compile(r"\b(?:trust\w*|u/?a|dtd|unitrust|grat|crat|crut|llc|l\.l\.c|llp|lllp|l\.?p|inc|corp|corporation|co|company|companies|"
                    r"partners|partnership|funds?|capital|holdings?|holdco|foundation|estate|ltd|limited|gst|f/b/o|fbo|c/o|t/a|investments?|investors?|"
                    r"groups?|associates|management|ventures?|advisors?|advisers?|family|families|entity|entities|affiliated|account|insurance|bank|gmbh|"
                    r"plc|caisse|slp|n\.a|s\.a|n\.v|b\.v|pension|plan|retirement|system|teachers?|university|government|ministry|asset|equity|securities|charitable|annuity|remainder|settlement|irrevocable|revocable|officers|directors|"
                    r"and)\b|[&/]|\bA[Ss]\s*$|\bSPI\b", re.I)

# First names that are hardly ever last names, written down by hand (z394): the lexicon only knows names our filings use often.
GIVEN = set("""
aamir abdellah abdul abigail abel adam adaire adele adriana adriane agnes ahmed ahmet ai-ling aileen aimee ajay akash akhil akio akira alain alana alberto
alejandra alejandro aleksandr aleksey alessandra alessandro alexandra alexandre alexei alexey alfonso alfredo alicia alison alissa allison alok alonzo alyssa
amanda amanpal amar amber amir amit amparo amy ana  anant andrea andreas andrei andres andrew andrey angela angelica angelique angelo anil anita anjali
ankit ankur ann anna annabelle anne annette annie anthony antoine antonella antonio antony anuj anurag april aravind arash ari ariel arjun armando arnaud arnon
arpad arthur artem artemis arturo arun arunkumar arvind asha ashish ashley ashok ashwin ashwini astrid asuka atif atul audrey aurelie avery avi avigal aviv
awny axel aylin aziz barbara barry beatrice beatriz becky benedetta benjamin bernadette bernardo bettina betty bevin bhavesh bhavin biju bipul birgit bjorn bobbi
bonnie brad bradford bradley brenda brendan brent bret brett brian bridget brigitte brody bronwen bruce bruno bryan caitlin camille candace cara carina carla
carlo carlos carmen carol carole carolina caroline carolyn carrie caryn cassandra catherine cathy cecilia cedric celeste celia celina celine cesar chad 
charlene charles charlotte chelsea cheryl chetan chirag chirfi chloe chris christa christian christie christina christine christoph christophe christopher
chukwuma cindy claire clara clarissa claude claudia claudio claus clement clemens clio clive colleen connie constance constantin cordel corinne cornelia courtney
cristian cristiano cristina curtis cynthia dagmar damien damon dan dana daniel daniela daniele danielle danny daphne darin darlene darren darryl dave david davide dawn dax
dean deanna debbie deborah debra deepak deirdre denise dennis derek dermot desmond detlef devin dhiren diana diane dianna didier diego dieter dilip dimitri dimitrios
dina dinesh dipak dirk divesh divya dmitri dmitry dominic dominique donald donna dora doreen doris dorothy douglas duncan dusan dwight eamon edgar edith
eduardo edward edwin efrain egon eileen eitan ekaterina elaine eleanor elena eli eliana elias elisa elisabeth eliyahu elizabeth ella ellen elliot elon elsa elsy emanuel
emil emilie emilio emily emma emmanuel enric enrico enrique eric erica erich erik erika erin ernest ernesto esteban esther ethan eugene eugenia eva evan evelyn
evgeny ezra fabio fabrice fabrizio farhad farid fatima federico felipe felix ferdinand fernando filippo fiona florence florian francesca francesco francine francisco
franco francois francoise frank franz frederic frederick frederik fredrick fredrik gabriel gabriela gabriele gabriella gabrielle gail gale ganesh gary gaurav geert gemma gene
genevieve georg george georges georgia gerald geraldine gerard gerhard gianluca gil gilbert gilles gina giorgio giovanni girish gisela giulia giuseppe glen glenn
gloria gonzalo gopal greg gregg gregory greta gretchen guido guillaume guillermo gunther gurpreet gustavo guy gwen gwendolyn hadi hal haley hamid hanna hannah hannes hans harald hari
harold harpreet harriet harsh harsha heather hector heidi helen helena helene helga hemant henri henrik henrique henry herbert herman hermann hernan hideki hikmet
hilary hillary himanshu hiroshi hiroyuki hitesh holly howard hrishikesh hubert hugo humberto ian iannis ignacio igor ilan ilana ilene iman imran inder indra ines ingrid inna
irene irina irving isabel isabella isabelle isaiah ismail itai ivan ivana ivonne jack jackie jacob jacqueline jacques jaime jake jamie jan jana jane janet janice janine jared
jasmine jason jasper javier jay jayne jayson jean jean-marc jean-michel jean-pierre jeanette jeanne jeff jeffery jeffrey jeffry jelena jenna jennifer jenny jens jeremiah jeremy jerome jerry
jesper jesse jessica jesus jim jitendra joachim joan joann joanna joanne joao joaquin jochen jodi jodie joe joel johan johanna johannes john johnny jon jonas jonathan jonathon jordana jorey jorg jorge
jose josefina joseph josephine josh joshua josue joy joyce juan juana juanita judith judy juergen jukka julia julian juliana julie juliet julio julius june jurgen justin justine kaitlin kamal kapil
karan karen karim karin karl karla karsten katarina kate katharina katharine katherine kathleen kathryn kathy katie katja katrina katsufumi katy kay kedar keeley keith kelly kendra kenichi kenji
kenneth kenny keri keriann kevin khaled khalid kieran kimberly kiran kirsten kirsty klaus krista kristen kristi kristian kristie kristin kristina kristine kristopher krzysztof  kunal kurt kyle
lakshmi lalit lanesha lara larry lars laszlo laura laurel lauren laurence laurent laurie lavanya leah leana leeam leif leigh leila lena leon leonard leonardo leonid leonie leonora lesley leslie
levi liam lila lilian liliana lillian linda lindsay lindsey lionel lisa liu-lin liz lloyd loic lora loren lorena lorenzo loretta lori lorraine lothar lou louis louisa louise luc luca lucas lucia luciana luciano
lucie lucien lucinda lucy ludovic luigi luis luisa lukas luke lutz lydia lyn lynda lynette lynn lynne madeleine madhavi madhu mahesh maksim malcolm malik mandy manfred manish manoj manuel manuela mara marc marcel marcela marcella
marcello marcelo marcia marco marcos marcus margaret margarita margo margot maria mariana marianna marianne maribel marie marilyn marina mario marion marisa marissa maritza marjorie mark marko markus marlene
marna marta martha martina marvin mary maryann masahiro masatoshi mateo mathew mathias mathieu mathilde matteo matthew matthias matthieu matts maureen maurice mauricio maurizio mauro max maxim maximilian maxine meera
megan megha mehdi melanie melinda melissa mercedes meredith merline meryl michael michaela michal michel michele michelle miguel mihir mike mikhail milan milena milind miles minako mindy ming-hsi miranda miriam miriame
mitchell mitesh mitsuhiro miwako miyuki mohamed mohammad mohammed mohan mohit mohnish mona monica monika monique morten moshe muhammad mukesh murali myriam nabil nadia nadine nancy naomi natalia natalie natasha
nathalie nathan nathaniel naveen  necip neeraj neha neil nelson neville niall niccolo nicholas nick nicola nicolas nicole nicoletta niels nigel nikhil nikki nikolai nikolaos nikos nilesh nils nina nino nishit nitin noam noel
noelle nolan nollaig nora noriko norma norman norbert nuno octavio olaf ole oleg olga oliver olivia olivier omar orazio orin orlando oscar oswaldo  pablo pamela pankaj paola paolo  paresh pascal pascale patrice patricia patricio patrick
patrizia patti paul paula paulina pauline paulo pavan pavel pawel pedro peggy penelope penny per persis peter petra phil philip philippa philippe phillip phyllis pierre piero pierpaolo piotr piyush placid prakash pranav  prashant pratik praveen
precious priscilla priya priyanka pierluigi rachael rachel rachna radhika raffaele raghu rahul rainer raj rajeev rajesh rajiv rakesh ralf ralph  ramesh ramon randall randy ranjan raphael rashmi raul ravi raymond rebecca reena regina reinhard remy renata renato
rene renee reshma revathi rhonda ricardo riccardo richard rick rico rita ritu rob robert roberta roberto robin rochelle roderick rodney rodolfo rodrigo roger rohan rohit roland rolf ron ronald ronnie rory rosalind rosalyn rosanna rosemary roxana roxanne ruben rudina rudolf rudolph
rudy rupert ruth ryan sabine sabrina sachin sally salvatore sam samantha samir samuel samvir sandeep sandra sandy sanjay sanjeev sanjiv sanket santhosh santiago sara sarah saranga sasha satish satoshi  saurabh scott sean sebastian selina
serena serge sergei sergey sergio seshadri seth shai shalini shane  shannon shantanu shari sharmila sharon shaun shauna shawn sheela sheila shelley shelly sherianne sherri sherry sheryl shinji shireen shirley shiv shlomo shravan shreya shridhar
shruti shyam siddharth sidney siegfried sigrid silvia silvio simon simona simone simonetta sivan skip sofia sonali sonalee sonia sonita sonja sonya soren sophia sophie  sridhar srikanth srini srinivas  stacey stacy staci stanley stefan stefania stefanie stefano
steffen stella stephan stephane stephanie stephen steve steven stuart subhash sudhir sujay sukhdeep suman sumit sundar sundaram sunil sunita suresh surya susan susana susanna susanne suzanne sven svetlana swati sylvain sylvia sylvie tadashi takashi takeshi tal tamar tamara tammy tania
tanuja tanya tara tarun tatiana tatsuya ted telisa teresa terence terrance terrence terri terry tetsuya thaddeus theodore theresa therese thibault thierry thomas tia tiffany tim timothy tina tobias todd tom tomas tommaso tommy toni tonya tonia tony toshiaki tracey traci tracy
travis trevor tricia tristan troy tulio tushar tyler udo ugo ulrich ulrike umberto umesh uri uriel ursula uwe vadim valentin valentina valeria valerie valery vanessa varun vasant vasily  venkatesh vera verena veronica veronique vicki vicky victoria vijay vikas vikram vikrant
vinay vincent vincenzo vineet vinod viola violet virginia vishal vitor vittorio vivek vivian viviana vivien vladimir vlad vojtech volker wajid walter wanda wayne wendy werner whitney wilhelm willem william winfried winnie wolfgang woodrow xavier yael  yann yannick yasmin yasuhiro
yazdi yolanda yoshihiro yoshiko yossi yuichi yuji yuki yuri yusuf yves yvette yvonne zachary zahra zeev zev zoe zoltan zubin
abhijit aditya alida allyson alpna amara andra anneke antje aparna archana ariane  arlene armin arne arnold astra augusto ava avishai aviva ayesha azita babak baiju bala balaji bandar bao-yen benoit bernard bertrand bertram beth beth-ann bharat bharti bihua birgitte boaz bogdan boris
brigid bruna caleb callie carey carmel caspar casper caterina chaim chantal charu che-chia cia cici clarence cleo clifford cody conor constantine cormac cory craig cristobal cyril cyrus dalia damian dara daria darius deanne deb demetrios denis diarmuid dietmar dikla dirkson dolores dorian doug dov eckhard
edmund efrat eifion elad elda eliza elke elliott elvira emre eoin erez eran erwin eunice faisal farah fayez fausto finola flavio frances francis  galit gaye gayle georgina gerd germano gerry geoffrey gerardo giles ginger giora gita gordana gunnar guofu haim hakan hana hanneke harish hassan hazel hedwig heiko
heinz herve hila hussein ibrahim iris irit isaac isidro israel ivar jaap jacek jacinto jacopo jagdeep jai jakob jalil janusz jaroslav jarrett javed jayant jaydeep jayesh jerzy jignesh jill jillian jin-sook joana joseph jozef jyoti kaan kalpana karina kathrin katrin kavita kazuhiro kazuo keiko keisuke ketan khoon kim-anh kishore koichi kosta kostas
krishnan laila laurens leandro leena leila lenore levent lior liora lisbeth liza ljubica lubomir ludwig magda magnus makoto  manju manoj margrit mariano marija marius mark-andre marleen marlies martijn martine mayank meg mehmet mehul mei-ling melih meir menachem michiel mick  mikko milos miroslav mirjam misha moira motti nadav nadir naoki narayan naresh nasser nawal
nayla nechama nicolai nicolo nihar nikita nikola nimrod nir niraj nirav nisha nitesh nizar odile ofer  olav omer omri orit osamu osman ozgur pallavi paloma panagiotis parag parveen patrik paulette pekka petr petros philipp pieter pilar pinchas poonam prabhakar pradeep pramod pravin rafael rafi rahel  rajan rajeshwari ramin ramya rania ranjit rashid ravinder ratinder rebekah rekha rina
rishi roald rogerio roisin roman ronan ronen ronit roopa rosa roslyn ruchi rui rukmini ryuichi sabina sabri sachiko sadia safra sagar said saleh salim salma sameer sami samina sandhya sangeeta santosh sarita sascha sasi satyajit saul savita sawsan seema senthil serdar shabana shabnam shabbir shahid shahram shailesh shaker shaleen shamim shana sharad shashank shefali sherif shira shiraz shlomi shobha shoshana shweta sima
sinead siobhan smita sohail solveig somesh stavros steen stig sudha sudheer sudip sujata suneel sunny suraj sushil sushma svein taher tahir takahiro takao takuya tamer tanja tanvi tariq tariku taro tasos tatyana tejas thea theo theodoros thorsten thilo tibor tilman timo tomasz tomoko torben tore torsten toru triveni tsutomu tuan tudor umar ushma usha uttam vaibhav valentino vandana vasilis vasiliki vasudha veena vesna vibhu
vidya vinita vipul viraj vishnu vivienne wael walid wassim wiebke wieslaw wim wojciech yaakov yair yaron yaser yash yasin yasser yehuda yigal yitzhak yogesh yonatan yoram yosef youssef yukio yusuke yutaka yuval zain zaheer zeynep ziad zohar zvi
mat thad lizanne ena ned jeb stu kip chip buddy bud bo zack abe gus hank jed lou mel moe pete russ sal sandi stan sue wes woody jefferson trish peg nan marty murray sheri terrie gayla kerrii shellye tosha tashtego titilope
dev harley naftali gumer michaune srilata seymour irwin maury marciano randa helmuth ajit maha olof anders penry malavika
torbjorn virendra ulice ravichandra monte alaine zongwei yachao wasef kira rollin clunet gennifer georganne dyan bryant
""".split())


class Lexicon:
    """How often a word is a last name, a first name or a middle name on the forms whose order is known."""

    def __init__(self, last=None, given=None, mid=None):
        self.last, self.given, self.mid = Counter(last or {}), Counter(given or {}), Counter(mid or {})
        self._sum()

    def _sum(self):
        self.n = {id(c): sum(c.values()) for c in (self.last, self.given, self.mid)}

    def p(self, counter, word, less=0):
        c, n = max(0, counter.get(word, 0) - less), self.n[id(counter)]
        if counter is self.given and word in GIVEN:
            c += 8
        return math.log((c + .3) / (n + .3 * 20000))

    def add(self, words, last_first):
        r = _reading(words, last_first, None)
        if r:
            self.last[r[0]] += 1
            if len(r[1]) > 1:
                self.given[r[1]] += 1
            for m in r[2]:
                if len(m) > 1:
                    self.mid[m] += 1

    def doc(self):
        slim = lambda c: dict(sorted(c.items()))      # noqa: E731
        return {"_schema": "valuatio-name-lexicon/v1", "version": VERSION,
                "note": "z394: how often a word is a last, first or middle name on the SEC forms whose order is known (Form 4: last name "
                        "first; 8-K and 10-Q: first name first). Built and read by pipeline/person_names.py.",
                "last": slim(self.last), "given": slim(self.given), "mid": slim(self.mid)}


def is_entity(name):
    n = str(name or "")
    if not n.isupper() and re.search(r"\b(?:SE|AS|AG|SA|NV|BV|AB)\s*$", n):
        return True                                          # 'TotalEnergies SE'
    return bool(ENTITY.search(n)) or bool(re.search(r"\d{2,}", re.sub(r"\S*\d,?\d*\s*$", "", n)))


def split(name):
    """A name -> {"words": [(as written, lower case)], "gen": 'jr' | None, "hon": where a title of address stands (0 first,
    else later) or None, "comma": True when 'Last, First'}. Nicknames in brackets, footnote numbers and degrees go."""
    n = re.sub(r"\s+", " ", str(name or "").replace("’", "'").replace("\xa0", " ")).strip()
    n = re.sub(r"\((?:[^)]*)\)|[“\"][^”\"]*[”\"]", " ", n)
    n = re.sub(r"\bet\s+al\b\.?", " ", n, flags=re.I)
    n = re.sub(r"\bPh\.?\s*D\b\.?", "PhD", n, flags=re.I)
    n = re.sub(r"\bM\.\s*D\b\.?", "MD", n)
    n = re.sub(r"(?<=[^\W\d_])\d[\d,]*|(?<!\S)\d[\d,]*(?!\S)", " ", n)
    n = re.sub(r"\b(O|D)'\s+(?=[A-Z])", r"\1'", n)                              # "O' Doherty"
    out, gen, hon, comma, seen_comma = [], None, None, False, False
    for tok in n.split():
        c = tok.endswith(",")
        w = tok.strip(".,;:*†‡")
        low = "".join(c for c in unicodedata.normalize("NFKD", w.lower()) if not unicodedata.combining(c))
        low = re.sub(r"[^\w-]|_", "", low).strip("-")
        if not re.search(r"[^\W\d_]", low):
            continue
        if low in _GEN:
            gen = gen or low
        elif low in _DEG:
            pass
        elif low in _HON:
            hon = len(out) if hon is None else hon
        else:
            if seen_comma and len(low) > 1:
                comma = True
            out.append((tok.strip(",;:*†‡"), low))
            if c and len(out) <= 3:
                seen_comma = True
    return {"words": out, "gen": gen, "hon": hon, "comma": comma}


def _initials(raw, low, mixed):
    return (len(low) == 1 or bool(re.fullmatch(r"(?:[A-Z]\.){2,3}|(?:[A-Z]\.)+[A-Z]", raw))                        # 'A.I.'
            or (mixed and len(low) in (2, 3) and raw.isupper() and (low[1] == "j" or not re.search(r"[aeiouy]", low))))    # 'KR', 'AJ'


def _reading(low, last_first, lex):
    """Words in one of the two orders -> (last name, first name, [the rest], a small penalty, how many words the last name takes)."""
    w = list(low)
    if len(w) < 2:
        return None
    if last_first:
        n = 1
        while len(w) - n >= 2 and w[n - 1] in _PART and not _given(w[n], lex):
            n += 1
        s, rest = w[n - 1], w[n:]
    else:
        n = 1
        while len(w) - n >= 2 and w[-n - 1] in _PART and len(w) - n - 1 >= 1:
            n += 1
        s, rest = w[-1], w[:-n]
    pen = 0.0
    g = rest[0]
    if len(g) == 1:                                       # 'J. Brad Delco', 'Delco A Brad': the first full word is the name
        full = next((x for x in rest if len(x) > 1), None)
        if full:
            rest = [full] + [x for x in rest if x is not full]
            pen, g = (-1.2 if last_first else -0.4), full
    return s, g, rest[1:], pen, n


def _given(word, lex):
    """Is this word better known as a first name? ('Martin' is both: then the forms' own counts decide.)"""
    w = word if word in GIVEN or not lex or lex.given.get(word) or lex.last.get(word) else word.split("-")[0]
    if not w:
        return False
    if lex and lex.last.get(w, 0) > 3 * (lex.given.get(w, 0) + 1):
        return False
    return w in GIVEN or (bool(lex) and lex.given.get(w, 0) > lex.last.get(w, 0))


def _look(counter, word, lex, less):
    """A hyphenated word nobody else has is read by its first part ('Beth-Ann', 'Robbin-Coker')."""
    if "-" in word and not counter.get(word) and word not in GIVEN:
        word, less = word.split("-")[0], 0
    return lex.p(counter, word, less)


def odds(name, source, lex, known=False):
    """One spelling -> the log odds that its last name comes first (None: nothing to choose - a company, one word).
    known: the spelling is itself in the lexicon (its own count is then left out)."""
    if is_entity(name):
        return None
    p = split(name)
    raw, low = [r for r, _ in p["words"]], [x for _, x in p["words"]]
    if len(low) < 2:
        return None
    mixed = not all(r.isupper() for r in raw if len(r) > 1)
    ini = [_initials(r, x, mixed) for r, x in p["words"]]
    low = [x[0] if i else x for x, i in zip(low, ini)]
    prose = source in ("8-K", "10-Q")
    if p["comma"] and not prose:
        return 12.0
    if ini[-1] and not ini[0] and not prose:                               # 'Dapice Joshua J.', 'Sridhar KR'
        return 9.0
    s = SOURCE.get(source, 0.0)
    if p["hon"] == 0:
        s -= 3                                               # 'Sir Martin E. Franklin'
    elif p["hon"]:
        s += 5                                               # 'Band Sir Jonathon'
    caps = [i for i, r in enumerate(raw) if len(re.sub(r"\W", "", r)) > 1 and r.isupper() and not ini[i]]
    if mixed and len(caps) == 1 and caps[0] in (0, len(raw) - 1):
        s += 6 if caps[0] == 0 else -6                       # 'KUOK Khoon Hua', 'Khoon Hua KUOK'

    def lp(last_first):
        last, g, mids, pen, _n = _reading(low, last_first, lex)
        own = 1 if known and last_first == (source == "Form 4") else 0
        if len(last) == 1:
            pen -= 6
        return (pen + _look(lex.last, last, lex, own) + (_look(lex.given, g, lex, own) if len(g) > 1 else -4)
                + sum(lex.p(lex.mid, m, own) for m in mids if len(m) > 1))
    o = s + lp(True) - lp(False)
    first, after, end = _given(low[0], lex), _given(next((x for x in low[1:] if len(x) > 1), ""), lex), _given(low[-1], lex)
    if source == "Form 4":                                   # the register's order stands unless the first word is a known first name
        return o if first else max(o, SURE)                  # ('Maureen Sullivan' was entered the other way round, 'Varkey Johnson' wasn't)
    if prose:
        return o if end and not first and not ini[-1] else min(o, -SURE)
    return o + (1 if after and not first else -1 if first and not end else 0)


def settle(rows, lex, said=None):
    """All spellings of one person at one company -> {"last": ('de', 'witte') or None, "sure": bool, "margin": x}.
    rows: [(name, source)]. said: the last name Review was told ('chen')."""
    votes, start, end = Counter(), [], []
    alls, filed = [], set()                                  # filed: the last names the SEC's own register gives (Form 4)
    for name, source in rows:
        low = [x for _, x in split(name)["words"]]
        if is_entity(name) or len(low) < 2:
            continue
        alls.append(low)
        o = odds(name, source, lex, known=source in ("Form 4", "8-K", "10-Q"))
        lf = o > 0
        r = _reading(low, lf, lex)
        votes[r[0]] += abs(o)
        if source == "Form 4" and lf:
            filed.add(r[0])
        (start if lf else end).append(low)
    if not votes:
        return {"last": None, "sure": False, "margin": 0.0}
    if said:
        return {"last": _span(alls, [str(said)], lex), "sure": True, "margin": 99.0, "said": True}
    for a in start:                                          # 'Cain Wettan Keeley' and 'Keeley Cain Wettan': a double last name
        for b in end:
            for n in (3, 2):
                if len(a) > n and ((len(b) > n and a[:n] == b[-n:]) or b[-1] == "-".join(a[:n])):      # + 'Caryn Seidman-Becker'
                    return {"last": tuple(a[:n]), "sure": True, "margin": 99.0}
    top = votes.most_common(2)
    margin = top[0][1] - (top[1][1] if len(top) > 1 else 0)
    return {"last": _span(alls, [top[0][0]], lex), "sure": margin >= SURE and not filed - {top[0][0]}, "margin": round(margin, 2)}


def _span(alls, core, lex):
    """The last name with its particles: 'witte' in 'Jan De Witte' -> ('de', 'witte')."""
    best = tuple(core)
    for low in alls:
        if low[:len(core)] == core or low[-len(core):] == core:
            pass
        i = next((i for i in range(len(low)) if low[i:i + len(core)] == core), None)
        if i is None:
            continue
        j = i
        while j > 0 and low[j - 1] in _PART and not (j - 1 == 0 and i + len(core) == len(low)):
            j -= 1
        if i + len(core) - j > len(best):
            best = tuple(low[j:i + len(core)])
    return best


def _nice(raw):
    if len(raw.strip(".")) == 1:
        return raw.strip(".").upper() + "."
    if raw.isupper() and len(raw) > 1 and not re.fullmatch(r"[A-Z]\.(?:[A-Z]\.?)+", raw):
        t = "-".join(x[:1].upper() + x[1:].lower() for x in raw.split("-"))
        t = re.sub(r"^(Mc|O')([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
        return t
    if raw.islower() and raw not in _PART and len(raw) > 1:
        return raw[:1].upper() + raw[1:]
    return raw


def show(name, last):
    """A spelling with the first name first: 'Stedke Trevor J.' -> 'Trevor J. Stedke', 'MORITZ ROBERT E JR' -> 'Robert E. Moritz Jr.'.
    last: settle()'s last name. As filed when it isn't at either end."""
    p = split(name)
    ws, low = p["words"], [x for _, x in p["words"]]
    if not last or is_entity(name) or len(ws) < 2:
        return plain(name)
    last = list(last)
    turn = None
    for cut in range(len(last)):                             # the whole last name, else what this spelling has of it
        sub = last[cut:]
        if low[:len(sub)] == sub:
            turn = len(sub)
            break
        if low[-len(sub):] == sub:
            break
    raw = [r for r, _ in ws]
    mixed = not all(r.isupper() for r in raw if len(r) > 1)
    nice = [r.strip(".") if _initials(r, x, mixed) and len(x) > 1 and "." not in r else _nice(r) for r, x in ws]
    if turn:
        nice = nice[turn:] + nice[:turn]
    return " ".join(nice) + (" " + _GEN[p["gen"]] if p["gen"] else "")


def plain(name):
    """A name as filed, only tidied: single spaces, title case when it is all capitals."""
    n = re.sub(r"\s+", " ", str(name or "")).strip().strip(",")
    if not n.isupper():
        return n
    if is_entity(n):
        return n.title()
    return " ".join(_GEN[w.strip(".,").lower()] if w.strip(".,").lower() in _GEN else _nice(w) for w in n.split())


def either(name):
    """The two ways an unsettled name can be read -> [{"last": 'chen', "shows": 'Yu Chen'}, {"last": 'yu', "shows": 'Chen Yu'}]."""
    low = [x for _, x in split(name)["words"] if len(x) > 1]
    if len(low) < 2:
        return []
    return [{"last": w, "shows": show(name, (w,))} for w in dict.fromkeys((low[-1], low[0]))]


def company(rows, lex, said=None, same=None):
    """One company's names put in order. rows: [(name, source, SEC filer number or None, name key)]; said: {name key: last name} from
    Review; same: name key -> the key it is merged into. One person's spellings are those with one key, or with one filer number and two
    words in common (a joint filing gives a trust and the people behind it one number). -> {"shown": {name: first name first}, "last":
    {key: 'de witte'}, "unsure": {key: [[name, source, filer number], ...]}} - an unsure name is in "shown" as filed."""
    rows = [r for r in dict.fromkeys((str(n), s, str(c) if c else None, k) for n, s, c, k in rows if n and k) if not is_entity(r[0])]
    low = [frozenset(x for _, x in split(n)["words"] if len(x) > 1) for n, *_ in rows]
    up = list(range(len(rows)))

    def find(i):
        while up[i] != i:
            i = up[i]
        return i
    first, by_cik = {}, {}
    for i, (n, _s, c, k) in enumerate(rows):
        k = (same or {}).get(k, k)
        if k in first:
            up[find(i)] = find(first[k])
        first.setdefault(k, i)
        for j in by_cik.get(c, ()) if c else ():
            if len(low[i] & low[j]) >= 2:
                up[find(i)] = find(j)
        by_cik.setdefault(c, []).append(i)
    groups = {}
    for i in range(len(rows)):
        groups.setdefault(find(i), []).append(rows[i])
    out = {"shown": {}, "last": {}, "unsure": {}}
    for g in groups.values():
        keys = sorted({k for *_x, k in g})
        told = next((said[k] for k in keys if (said or {}).get(k) not in (None, "unsure")), None)
        s = settle([(n, src) for n, src, *_x in g], lex, told)
        for n, src, c, k in g:
            out["shown"][n] = show(n, s["last"]) if s["sure"] else plain(n)
            if s["sure"]:
                out["last"][k] = " ".join(s["last"])
            elif s["last"]:                                  # one question per person: under the key with the most words
                out["unsure"].setdefault(max(keys, key=lambda x: (len(x.split("-")), x)), []).append([n, src, c])
    return out


def bare(name):
    """The one word of a name that is only one ('Stedke', 'Mr. Burgess', 'Katy') - None for a fuller name or initials."""
    if is_entity(name):
        return None
    w = [x for _, x in split(name)["words"]]
    return w[0] if len(w) == 1 and len(w[0]) > 1 else None


def who(people, said):
    """Whom does a name in a text mean at this company? people: [{name, last, also: [...], ...}] (data/sec/names). -> (person or None, why).
    The same words in either order; a first and a last name without the middle one; a last name alone when one person has it."""
    w = [x for _, x in split(said)["words"] if len(x) > 1]
    if not w or is_entity(said):
        return None, "no name"
    sets = [(p, [set(x for _, x in split(n)["words"] if len(x) > 1) for n in [p.get("name")] + list(p.get("also") or [])]) for p in people or []]
    if len(w) == 1:
        hit = [p for p in people or [] if w[0] in str(p.get("last") or "").split()[-1:]]
        return (hit[0], "the only one with that last name") if len(hit) == 1 else (None, f"{len(hit)} people with that last name")
    s = set(w)
    hit = [p for p, xs in sets if s in xs]
    if not hit:
        hit = [p for p, xs in sets if any(s <= x or (len(x) > 1 and x <= s) for x in xs)]
    return (hit[0], "the same words") if len(hit) == 1 else (None, "no one" if not hit else f"{len(hit)} people fit")


# ------------------------------------------------------------------------------------------------- the lexicon's file
def build(docs):
    """The lexicon from the company files: Form 4 owners (last name first), 8-K and 10-Q names (first name first)."""
    a, b = set(), set()
    for d in docs:
        a |= {x.get("owner") for x in d.get("insiderTx") or []} | {x.get("name") for x in (d.get("f4People") or {}).values()}
        b |= {x.get("name") for x in d.get("k502") or []} | {x.get("name") for x in ((d.get("periodic") or {}).get("plans") or [])}
    lex = Lexicon()
    for names, lf in ((a, True), (b, False)):
        for n in sorted(x for x in names if x and not is_entity(x)):
            lex.add([x for _, x in split(n)["words"]], lf)
    lex._sum()
    return lex


def load(path=None):
    try:
        d = json.loads(Path(path or LEX_FILE).read_text())
        return Lexicon(d["last"], d["given"], d["mid"])
    except Exception:                                        # noqa: BLE001 - no file yet: the forms' own order and GIVEN decide
        return Lexicon()


def save(lex, path=None):
    p = Path(path or LEX_FILE)
    body = json.dumps(lex.doc(), indent=0, sort_keys=True, ensure_ascii=False)
    if p.exists() and p.read_text() == body:
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body)
    return True
