package com.privi.cinema.nativeapp;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.util.Base64;
import android.view.View;
import android.view.WindowManager;
import android.webkit.*;
import android.widget.FrameLayout;
import android.widget.Toast;
import android.widget.Button;
import android.view.Gravity;
import android.view.WindowInsets;
import android.os.Build;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import androidx.webkit.JavaScriptReplyProxy;
import org.json.*;
import java.io.*;
import java.util.*;

public class MainActivity extends Activity {
 private static final String ORIGIN="https://privi-cinema-demo.onrender.com";
 private WebView web;
 private FrameLayout root;
 private ValueCallback<Uri[]> picker;
 private WebChromeClient.CustomViewCallback fullscreenCallback;
 private View fullscreen;
 private TextToSpeech tts;
 private boolean ready=false;
 private static final int PICK=310, SAVE=311;
 private static final int MAX_AUDIO=4*1024*1024, MAX_EXPORT=150*1024*1024;
 private Pending pending;
 private OutputStream exportStream;
 private JavaScriptReplyProxy saveReply;
 private String saveId;
 private long exportSize,exportWritten;
 private static class Pending {
  String id; File file; JavaScriptReplyProxy reply;
  Pending(String i,File f,JavaScriptReplyProxy r){id=i;file=f;reply=r;}
 }
 private boolean trusted(Uri u){return u!=null&&"https".equals(u.getScheme())&&"privi-cinema-demo.onrender.com".equals(u.getHost())&&(u.getPort()==-1||u.getPort()==443)&&u.getUserInfo()==null;}
 private void answer(JavaScriptReplyProxy reply,String id,boolean ok,JSONObject data,String error){
  try{JSONObject out=new JSONObject();out.put("id",id);out.put("ok",ok);if(data!=null)out.put("data",data);if(error!=null)out.put("error",error);reply.postMessage(out.toString());}catch(Exception ignored){}
 }
 private JSONObject result(String key,Object value)throws JSONException{return new JSONObject().put(key,value);}
 private void fail(Pending p,String reason){if(p==null)return;p.file.delete();answer(p.reply,p.id,false,null,reason);}
 private void finish(String id,boolean ok){
  runOnUiThread(()->{
   Pending p=pending;if(p==null||!p.id.equals(id))return;pending=null;
   try{if(!ok||p.file.length()<44||p.file.length()>MAX_AUDIO)throw new IOException("Speech generation failed or audio exceeds 4 MB.");
    byte[] audio=new byte[(int)p.file.length()];try(DataInputStream in=new DataInputStream(new FileInputStream(p.file))){in.readFully(audio);}
    answer(p.reply,p.id,true,result("wav",Base64.encodeToString(audio,Base64.NO_WRAP)),null);
   }catch(Exception e){answer(p.reply,p.id,false,null,e.getMessage());}finally{p.file.delete();}
  });
 }
 @Override public void onCreate(Bundle b){
  super.onCreate(b);getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
  root=new FrameLayout(this);web=new WebView(this);root.addView(web,new FrameLayout.LayoutParams(-1,-1));setContentView(root);
  // Android 15 draws behind the system bars. Keep the studio controls reachable.
  if(Build.VERSION.SDK_INT>=35){
   root.setOnApplyWindowInsetsListener((view,insets)->{
    android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
    view.setPadding(bars.left,bars.top,bars.right,bars.bottom);
    return insets;
   });
   root.requestApplyInsets();
  }
  root.setBackgroundColor(0xff0a0b0e);
  web.setBackgroundColor(0xff0a0b0e);
  Button retry=new Button(this);
  retry.setVisibility(View.GONE);
  retry.setOnClickListener(v->{retry.setVisibility(View.GONE);web.reload();});
  root.addView(retry,new FrameLayout.LayoutParams(-2,-2,Gravity.CENTER));
  WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);s.setDomStorageEnabled(true);s.setAllowFileAccess(false);s.setAllowContentAccess(true);s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);s.setMediaPlaybackRequiresUserGesture(true);s.setUserAgentString(s.getUserAgentString()+" PriviNative/40");
  CookieManager.getInstance().setAcceptCookie(true);CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
  web.setWebViewClient(new WebViewClient(){
   @Override public void onPageStarted(WebView v,String url,android.graphics.Bitmap icon){
    retry.setVisibility(View.GONE);
   }
   @Override public void onReceivedError(WebView v,WebResourceRequest r,WebResourceError error){
    if(r.isForMainFrame()&&trusted(r.getUrl())){
     retry.setText("Reconnect to PRIVI");
     retry.setVisibility(View.VISIBLE);
    }
   }
   @Override public void onReceivedHttpError(WebView v,WebResourceRequest r,WebResourceResponse error){
    if(r.isForMainFrame()&&trusted(r.getUrl())&&error.getStatusCode()>=500){
     retry.setText("Studio unavailable · Try again");
     retry.setVisibility(View.VISIBLE);
    }
   }
   @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){
    if(trusted(r.getUrl()))return false;
    if(r.isForMainFrame()&&"https".equals(r.getUrl().getScheme()))Toast.makeText(MainActivity.this,"Only PRIVI pages open in the app.",Toast.LENGTH_SHORT).show();
    return true;
   }
  });
  web.setWebChromeClient(new WebChromeClient(){
   @Override public boolean onShowFileChooser(WebView w,ValueCallback<Uri[]> cb,FileChooserParams params){
    if(picker!=null)picker.onReceiveValue(null);picker=cb;
    try{startActivityForResult(params.createIntent(),PICK);return true;}catch(Exception e){picker.onReceiveValue(null);picker=null;Toast.makeText(MainActivity.this,"No file picker available.",Toast.LENGTH_LONG).show();return true;}
   }
   @Override public void onShowCustomView(View v,CustomViewCallback cb){
    if(fullscreen!=null){cb.onCustomViewHidden();return;}fullscreen=v;fullscreenCallback=cb;web.setVisibility(View.GONE);root.addView(v,new FrameLayout.LayoutParams(-1,-1));
   }
   @Override public void onHideCustomView(){hideFullscreen();}
  });
  if(WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)){
   WebViewCompat.addWebMessageListener(web,"PriviNative",Collections.singleton(ORIGIN),(v,m,o,main,reply)->{
    if(!main||!trusted(o)||!trusted(Uri.parse(web.getUrl()==null?"":web.getUrl())))return;
    String id="";
    try{
     String raw=m.getData();if(raw==null||raw.length()>400000)throw new JSONException("Request too large.");
     JSONObject j=new JSONObject(raw);id=j.optString("id");String op=j.optString("op");
     if(!id.matches("[A-Za-z0-9_-]{1,80}"))throw new JSONException("Invalid request.");
     switch(op){
      case "voices": {
       if(!ready)throw new IOException("Android speech engine is not ready. Enable text-to-speech in phone settings.");
       JSONArray voices=new JSONArray();Set<Voice> all=tts.getVoices();
       if(all!=null)for(Voice voice:all){if(!voice.isNetworkConnectionRequired()&&voices.length()<150)voices.put(new JSONObject().put("name",voice.getName()).put("locale",voice.getLocale().toLanguageTag()).put("label",voice.getLocale().getDisplayName()+" · "+voice.getName()));}
       answer(reply,id,true,result("voices",voices),null);break;
      }
      case "speak": {
       if(!ready)throw new IOException("Android speech engine is not ready.");
       if(pending!=null)throw new IOException("Another speech generation is running.");
       String text=j.optString("text"),locale=j.optString("locale"),name=j.optString("voice");
       if(text.trim().isEmpty()||text.length()>700||locale.length()>25||name.length()>200)throw new IOException("Use 1–700 characters of dialogue.");
       Locale wanted=Locale.forLanguageTag(locale);Voice chosen=null;Set<Voice> all=tts.getVoices();
       if(all!=null)for(Voice voice:all){if(voice.isNetworkConnectionRequired()||!voice.getLocale().getLanguage().equals(wanted.getLanguage()))continue;if(!name.isEmpty()&&voice.getName().equals(name)){chosen=voice;break;}if(name.isEmpty()&&(chosen==null||voice.getLocale().equals(wanted)))chosen=voice;}
       if(chosen==null||tts.setVoice(chosen)!=TextToSpeech.SUCCESS)throw new IOException("No matching installed offline voice. Install this language in Android text-to-speech settings.");
       tts.setSpeechRate((float)Math.max(.7,Math.min(1.3,j.optDouble("rate",1))));tts.setPitch((float)Math.max(.7,Math.min(1.3,j.optDouble("pitch",1))));
       File file=File.createTempFile("privi-voice-",".wav",getCacheDir());pending=new Pending(id,file,reply);
       if(tts.synthesizeToFile(text,new Bundle(),file,id)!=TextToSpeech.SUCCESS){Pending p=pending;pending=null;fail(p,"Android speech synthesis rejected the request.");}
       final String uid=id;web.postDelayed(()->{if(pending!=null&&pending.id.equals(uid)){Pending p=pending;pending=null;tts.stop();fail(p,"Speech synthesis timed out.");}},60000);
       break;
      }
      case "stop": {if(pending!=null){Pending p=pending;pending=null;tts.stop();fail(p,"Speech cancelled.");}answer(reply,id,true,null,null);break;}
      case "saveStart": {
       if(saveReply!=null||exportStream!=null)throw new IOException("Another export is active.");
       long size=j.optLong("size",-1);String mime=j.optString("mime");String name=j.optString("name");
       if(size<=0||size>MAX_EXPORT||!Arrays.asList("video/webm","video/mp4","application/json","audio/wav").contains(mime)||!name.matches("[A-Za-z0-9_.-]{1,80}"))throw new IOException("Unsupported export.");
       Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(mime).putExtra(Intent.EXTRA_TITLE,name);
       saveReply=reply;saveId=id;exportSize=size;exportWritten=0;
       try{startActivityForResult(intent,SAVE);}catch(Exception e){saveReply=null;throw e;}break;
      }
      case "saveChunk": {
       if(exportStream==null)throw new IOException("Select a save location first.");
       byte[] chunk=Base64.decode(j.optString("chunk"),Base64.NO_WRAP);
       if(chunk.length==0||chunk.length>240000||exportWritten+chunk.length>exportSize){closeExport();throw new IOException("Invalid export data.");}
       try{exportStream.write(chunk);exportWritten+=chunk.length;}catch(IOException e){closeExport();throw e;}
       answer(reply,id,true,null,null);break;
      }
      case "saveEnd": {
       boolean complete=exportStream!=null&&exportWritten==exportSize;closeExport();
       if(!complete)throw new IOException("Incomplete export.");
       answer(reply,id,true,null,null);break;
      }
      case "saveCancel": {closeExport();answer(reply,id,true,null,null);break;}
      default:throw new JSONException("Unknown native request.");
     }
    }catch(Exception e){answer(reply,id,false,null,e.getMessage()==null?"Native request failed.":e.getMessage());}
   });
  }
  tts=new TextToSpeech(this,status->{ready=status==TextToSpeech.SUCCESS;});
  tts.setOnUtteranceProgressListener(new UtteranceProgressListener(){
   @Override public void onStart(String id){}
   @Override public void onDone(String id){finish(id,true);}
   @Override public void onError(String id){finish(id,false);}
  });
  web.loadUrl(ORIGIN+"/account.html?v=40");
 }
 private void closeExport(){if(exportStream!=null)try{exportStream.close();}catch(IOException ignored){}exportStream=null;exportSize=0;exportWritten=0;}
 private void hideFullscreen(){if(fullscreen!=null){root.removeView(fullscreen);fullscreen=null;web.setVisibility(View.VISIBLE);if(fullscreenCallback!=null)fullscreenCallback.onCustomViewHidden();fullscreenCallback=null;}}
 @Override protected void onActivityResult(int req,int result,Intent data){
  super.onActivityResult(req,result,data);
  if(req==PICK&&picker!=null){ValueCallback<Uri[]> cb=picker;picker=null;cb.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result,data));}
  if(req==SAVE&&saveReply!=null){JavaScriptReplyProxy r=saveReply;String id=saveId;saveReply=null;saveId=null;
   try{if(result!=RESULT_OK||data==null||data.getData()==null)throw new IOException("Save cancelled.");exportStream=getContentResolver().openOutputStream(data.getData(),"w");if(exportStream==null)throw new IOException("Unable to save file.");answer(r,id,true,null,null);}catch(Exception e){closeExport();answer(r,id,false,null,e.getMessage());}
  }
 }
 @Override protected void onPause(){
  CookieManager.getInstance().flush();
  if(web!=null)web.onPause();
  super.onPause();
 }
 @Override protected void onResume(){
  super.onResume();
  if(web!=null)web.onResume();
 }
 @Override public void onBackPressed(){if(fullscreen!=null)hideFullscreen();else if(web.canGoBack())web.goBack();else super.onBackPressed();}
 @Override protected void onDestroy(){if(picker!=null)picker.onReceiveValue(null);if(pending!=null){pending.file.delete();pending=null;}closeExport();if(tts!=null){tts.stop();tts.shutdown();}if(web!=null)web.destroy();super.onDestroy();}
}
