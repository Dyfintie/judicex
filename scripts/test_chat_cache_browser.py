# Run against a disposable local server; creates fictional chat fixtures.
import json
import os
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser_type = getattr(p, os.environ.get('JUDICEX_TEST_BROWSER', 'firefox'))
    executable = os.environ.get('JUDICEX_BROWSER_EXECUTABLE')
    browser = browser_type.launch(executable_path=executable)
    context=browser.new_context()
    base=os.environ.get('JUDICEX_TEST_URL', 'http://127.0.0.1:5053')
    def create(title):
        return context.request.post(base+'/api/chat-sessions',data={'title':title}).json()['session']['id']
    a=create('Fictional long chat'); b=create('Fictional other chat')
    for i in range(65): context.request.post(base+'/api/chat-sessions/'+a+'/messages',data={'role':'user','content':f'Fictional message {i}'})
    page=context.new_page(); errors=[];page.on('pageerror',lambda e:errors.append(str(e))); page.goto(base+'/settings');page.wait_for_function('state.chatSessions.length >= 2')
    page.evaluate('(id)=>loadChatSession(id)',a)
    assert 'Fictional message 64' in page.locator('#messageList').inner_text()
    assert 'Fictional message 0\n' not in page.locator('#messageList').inner_text()
    page.get_by_role('button',name='Load older messages').evaluate('(button)=>button.click()');page.wait_for_function('chatCache.get(state.activeChatSessionId).messages.length === 65')
    page.evaluate('(id)=>loadChatSession(id)',b);page.evaluate('(id)=>loadChatSession(id)',a)
    assert page.evaluate('chatCache.size')==2
    # Losing the assistant save response must not duplicate either message or regenerate.
    counts={'model':0,'lost':False}
    def model(route):
        counts['model']+=1
        route.fulfill(status=200,content_type='text/event-stream',body='event: result\ndata: '+json.dumps({'answer':'Fictional saved reply','status':'ok','citations':[]})+'\n\n')
    page.route('**/api/answer/stream',model)
    def save(route):
        if route.request.method=='POST' and route.request.post_data_json.get('role')=='assistant' and not counts['lost']:
            counts['lost']=True
            route.fetch()
            route.abort('failed')
        else: route.continue_()
    page.route('**/api/chat-sessions/*/messages',save)
    page.locator('#questionInput').fill('Fictional retry question');page.locator('#chatForm').evaluate('(form)=>form.requestSubmit()')
    page.get_by_role('button',name='Retry',exact=True).wait_for()
    page.get_by_role('button',name='Retry',exact=True).click()
    page.wait_for_function('pendingChatTurn === null && !state.sendingChat')
    assert counts['model']==1, counts
    messages=context.request.get(base+'/api/chat-sessions/'+a).json()['session']['messages']
    assert sum(m['content']=='Fictional retry question' for m in messages)==1
    assert sum(m['content']=='Fictional saved reply' for m in messages)==1
    assert page.evaluate('chatCache.size')==0
    page.evaluate('(id)=>loadChatSession(id)',b)
    page.evaluate('(id)=>deleteChatSession(id)',b)
    assert page.evaluate('state.activeChatSessionId')==''
    page.evaluate('(id)=>loadChatSession(id)',a)
    assert page.evaluate('state.recentUserTurns.length') > 0
    page.evaluate('invalidateChatCache("/api/auth/logout", false)')
    assert not page.evaluate('state.recentUserTurns.length || chatCache.size')
    assert page.locator('#messageList').inner_text() == ''
    assert not errors, errors
    context.request.delete(base+'/api/chat-sessions/'+a)
    browser.close()
    print('PASS browser pagination, cache, lost-save retry, single generation, invalidation, deletion')
